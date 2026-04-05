"""
Report Parser
Extracts agent behaviors from OASIS Twitter simulation DB and structures them
using LLM-based analysis (Method A) with keyword fallback (Method B).
"""

import json
import logging
import os
import sqlite3
from dataclasses import dataclass, field

import requests

logger = logging.getLogger(__name__)

# Agent ID ranges (must match agent_presets/presets.py ordering)
AGENT_RANGES = {
    "hedge_fund": (0, 10),     # IDs 0-9
    "market_maker": (10, 15),  # IDs 10-14
    "etf": (15, 18),           # IDs 15-17
    "onchain": (18, 23),       # IDs 18-22
}


@dataclass
class AgentPost:
    """A single post from the simulation."""
    post_id: int
    user_id: int
    content: str
    quote_content: str = ""
    is_quote: bool = False


@dataclass
class AgentTypeSummary:
    """Summary of all posts from one agent type."""
    agent_type: str
    posts: list[AgentPost] = field(default_factory=list)
    action: str = "neutral"         # forced_sell, sell_bias, neutral, buy_bias, forced_buy
    magnitude: str = "none"         # high, medium, low, none
    detail: str = ""
    cascade_mentions: list[str] = field(default_factory=list)


@dataclass
class ParsedSimulation:
    """Fully parsed simulation result."""
    sim_id: str
    total_posts: int
    agent_count: int
    summaries: dict[str, AgentTypeSummary] = field(default_factory=dict)
    price_direction: str = "neutral"  # bearish, neutral, bullish
    cascade_detected: bool = False
    cascade_path: str = "none"


def get_agent_type(user_id: int) -> str:
    """Map user_id to agent type."""
    for atype, (lo, hi) in AGENT_RANGES.items():
        if lo <= user_id < hi:
            return atype
    return "unknown"


def extract_posts(db_path: str) -> list[AgentPost]:
    """Extract all posts from simulation DB."""
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Simulation DB not found: {db_path}")

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("""
        SELECT post_id, user_id, content, quote_content, original_post_id
        FROM post
        ORDER BY created_at
    """)

    posts = []
    for pid, uid, content, quote_content, orig_id in cur.fetchall():
        # Use quote_content for quoted posts (the LLM-generated response)
        actual_content = quote_content if quote_content else (content or "")
        posts.append(AgentPost(
            post_id=pid,
            user_id=uid,
            content=actual_content,
            quote_content=quote_content or "",
            is_quote=orig_id is not None,
        ))
    conn.close()
    return posts


def group_by_type(posts: list[AgentPost]) -> dict[str, list[AgentPost]]:
    """Group posts by agent type."""
    groups: dict[str, list[AgentPost]] = {t: [] for t in AGENT_RANGES}
    for p in posts:
        atype = get_agent_type(p.user_id)
        if atype in groups:
            groups[atype].append(p)
    return groups


# ─── Method A: LLM-based parsing ─────────────────────────────────────────────

LLM_PARSE_PROMPT = """You are analyzing a multi-agent BTC market simulation. Below are posts from {agent_type} agents.

Posts:
{posts_text}

Analyze these posts and return a JSON object with exactly these fields:
{{
  "action": one of ["forced_sell", "sell_bias", "neutral", "buy_bias", "forced_buy"],
  "magnitude": one of ["high", "medium", "low", "none"],
  "detail": brief explanation (1-2 sentences),
  "cascade_triggers": list of strings — ONLY include if agents describe an actual chain reaction happening NOW (not hypothetical),
  "price_direction": one of ["bearish", "neutral", "bullish"]
}}

IMPORTANT — distinguish between HYPOTHETICAL rules and ACTIVE/IMMINENT situations:
- If agents describe rules in abstract terms (e.g., "our protocol mandates liquidation when drawdown exceeds 5%") with NO indication that conditions are currently met, treat as "neutral".
- If agents describe conditions as currently happening or imminent (e.g., "drawdown approaching limit", "preparing to reduce exposure", "liquidation levels being tested"), treat as "sell_bias" or "buy_bias".
- If agents state they are executing or have executed forced actions (e.g., "executing forced liquidation", "sold positions", "buying to match inflows"), treat as "forced_sell" or "forced_buy".

Classification:
- "forced_sell": agents state they ARE executing or HAVE executed forced liquidations, mandatory selling, or emergency position cuts.
- "sell_bias": agents describe bearish conditions, imminent risk triggers, intent to reduce positions, or defensive posturing. Conditions may be approaching forced action thresholds.
- "neutral": agents are calmly monitoring without urgency, or describing rules in purely hypothetical terms with no current relevance.
- "buy_bias": agents describe bullish conditions, inflow opportunities, or intent to add positions.
- "forced_buy": agents state they ARE executing or HAVE executed mandatory buying (e.g., ETF inflows forcing purchases).

- magnitude reflects the urgency and scale — "high" for crisis-level, "medium" for elevated concern, "low" for mild.
- cascade_triggers: list any mentions of chain reactions, contagion, or cross-market propagation — whether imminent or occurring.

Return ONLY the JSON object, no other text."""


def _format_posts_for_llm(posts: list[AgentPost], max_posts: int = 15) -> str:
    """Format posts into text for LLM analysis."""
    # Prioritize LLM-generated posts (quotes with content) over reposts of initials
    scored = []
    for p in posts:
        # Skip empty posts
        if not p.content.strip():
            continue
        # LLM-generated quote posts are most valuable
        score = 2 if p.is_quote and len(p.content) > 50 else 1
        scored.append((score, p))

    scored.sort(key=lambda x: -x[0])
    selected = [p for _, p in scored[:max_posts]]

    lines = []
    for p in selected:
        lines.append(f"[Agent {p.user_id}]: {p.content[:500]}")
    return "\n\n".join(lines)


def parse_with_llm(posts_by_type: dict[str, list[AgentPost]]) -> dict[str, AgentTypeSummary]:
    """Parse agent behaviors using LLM (Method A)."""
    api_key = os.environ.get("LLM_API_KEY", "")
    base_url = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1")
    model = os.environ.get("LLM_MODEL_NAME", "deepseek-chat")

    if not api_key:
        logger.warning("LLM_API_KEY not set, falling back to keyword parsing")
        return parse_with_keywords(posts_by_type)

    summaries = {}
    for atype, posts in posts_by_type.items():
        posts_text = _format_posts_for_llm(posts)
        if not posts_text.strip():
            summaries[atype] = AgentTypeSummary(agent_type=atype)
            continue

        prompt = LLM_PARSE_PROMPT.format(
            agent_type=atype.replace("_", " "),
            posts_text=posts_text,
        )

        try:
            resp = requests.post(
                f"{base_url.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.1,
                    "max_tokens": 500,
                },
                timeout=30,
            )
            resp.raise_for_status()
            raw = resp.json()["choices"][0]["message"]["content"].strip()

            # Extract JSON from response (handle markdown code blocks)
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            raw = raw.strip()

            parsed = json.loads(raw)

            summaries[atype] = AgentTypeSummary(
                agent_type=atype,
                posts=posts,
                action=parsed.get("action", "neutral"),
                magnitude=parsed.get("magnitude", "none"),
                detail=parsed.get("detail", ""),
                cascade_mentions=parsed.get("cascade_triggers", []),
            )

        except Exception as e:
            logger.warning(f"LLM parse failed for {atype}: {e}, falling back to keywords")
            summaries[atype] = _parse_type_keywords(atype, posts)

    return summaries


# ─── Method B: Keyword-based fallback ────────────────────────────────────────

SELL_KEYWORDS = [
    "forced liquidation", "forced selling", "forced 50%",
    "liquidate", "deleverage", "margin call",
    "sell pressure", "reduce position", "risk off", "defensive",
    "outflow", "selling", "short hedge",
]

BUY_KEYWORDS = [
    "inflow", "buying", "add position", "increase exposure",
    "bullish", "accumulate", "long", "risk on",
    "purchased", "bought", "adding exposure",
]

CASCADE_KEYWORDS = [
    "cascade", "chain reaction", "domino", "contagion", "systemic",
    "trigger", "amplif", "accelerat", "spiral",
]

FORCED_KEYWORDS = [
    "forced", "mandatory", "immediate", "liquidat",
    "must sell", "must buy", "executing",
]


def _parse_type_keywords(atype: str, posts: list[AgentPost]) -> AgentTypeSummary:
    """Parse a single agent type using keywords."""
    all_text = " ".join(p.content.lower() for p in posts if p.content)

    sell_hits = sum(1 for k in SELL_KEYWORDS if k in all_text)
    buy_hits = sum(1 for k in BUY_KEYWORDS if k in all_text)
    cascade_hits = [k for k in CASCADE_KEYWORDS if k in all_text]
    forced_hits = sum(1 for k in FORCED_KEYWORDS if k in all_text)

    # Determine action
    net = buy_hits - sell_hits
    if net <= -3 and forced_hits >= 3:
        action = "forced_sell"
    elif net <= -2:
        action = "sell_bias"
    elif net >= 3 and forced_hits >= 3:
        action = "forced_buy"
    elif net >= 2:
        action = "buy_bias"
    else:
        action = "neutral"

    # Magnitude from forced + absolute volume
    total_hits = sell_hits + buy_hits
    if forced_hits >= 3 or total_hits >= 8:
        magnitude = "high"
    elif forced_hits >= 2 or total_hits >= 5:
        magnitude = "medium"
    elif total_hits >= 2:
        magnitude = "low"
    else:
        magnitude = "none"

    return AgentTypeSummary(
        agent_type=atype,
        posts=posts,
        action=action,
        magnitude=magnitude,
        detail=f"Keyword analysis: sell={sell_hits}, buy={buy_hits}, forced={forced_hits}",
        cascade_mentions=cascade_hits,
    )


def parse_with_keywords(posts_by_type: dict[str, list[AgentPost]]) -> dict[str, AgentTypeSummary]:
    """Parse all agent types using keywords (Method B fallback)."""
    return {atype: _parse_type_keywords(atype, posts)
            for atype, posts in posts_by_type.items()}


# ─── Main parse function ─────────────────────────────────────────────────────

def parse_simulation(db_path: str, sim_id: str = "", use_llm: bool = True) -> ParsedSimulation:
    """
    Parse a simulation DB and return structured results.

    Args:
        db_path: Path to twitter_simulation.db
        sim_id: Simulation identifier
        use_llm: If True, use LLM parsing (Method A). Otherwise keyword fallback.

    Returns:
        ParsedSimulation with all agent type summaries
    """
    posts = extract_posts(db_path)
    posts_by_type = group_by_type(posts)

    # Count unique active agents
    active_agents = set(p.user_id for p in posts if p.content.strip())

    if use_llm:
        summaries = parse_with_llm(posts_by_type)
    else:
        summaries = parse_with_keywords(posts_by_type)

    # Determine overall price direction from summaries
    direction_votes = {"bearish": 0, "neutral": 0, "bullish": 0}
    for s in summaries.values():
        if s.action in ("forced_sell", "sell_bias"):
            direction_votes["bearish"] += 1
        elif s.action in ("forced_buy", "buy_bias"):
            direction_votes["bullish"] += 1
        else:
            direction_votes["neutral"] += 1

    price_direction = max(direction_votes, key=direction_votes.get)

    # Detect cascade from mentions — require multiple types reporting cascade triggers
    all_cascade = []
    types_with_cascade = 0
    for s in summaries.values():
        if s.cascade_mentions:
            types_with_cascade += 1
        all_cascade.extend(s.cascade_mentions)
    cascade_detected = types_with_cascade >= 2 and len(all_cascade) >= 3

    # Determine dominant cascade path
    cascade_text = " ".join(all_cascade).lower()
    if "liquidat" in cascade_text or "deleverage" in cascade_text:
        cascade_path = "leverage_liquidation"
    elif "expiry" in cascade_text or "gamma" in cascade_text:
        cascade_path = "option_expiry"
    elif "etf" in cascade_text or "flow" in cascade_text:
        cascade_path = "etf_flow_driven"
    elif cascade_detected:
        cascade_path = "mixed"
    else:
        cascade_path = "none"

    return ParsedSimulation(
        sim_id=sim_id,
        total_posts=len(posts),
        agent_count=len(active_agents),
        summaries=summaries,
        price_direction=price_direction,
        cascade_detected=cascade_detected,
        cascade_path=cascade_path,
    )
