"""
Cascade Estimator
Calculates Cascade Probability [0.0 ~ 1.0] from simulation results.

Cascade definition (Design Doc Section 6.1):
  1 agent type's forced action propagates to 2+ other agent types = cascade.

For a single run: analyzes inter-agent-type references and forced action chains.
For multi-run: cascade_prob = runs_with_cascade / total_runs.
"""

import re
from .report_parser import ParsedSimulation, AgentTypeSummary

# Cross-reference keywords: when agent type A mentions concepts from agent type B
CROSS_REFERENCES = {
    "hedge_fund": {
        "market_maker": ["gamma", "delta", "hedg", "options", "vol", "mm", "market maker"],
        "etf": ["etf", "flow", "inflow", "outflow", "gbtc", "ibit"],
        "onchain": ["health factor", "aave", "compound", "maker", "defi", "tvl", "protocol", "on-chain", "onchain"],
    },
    "market_maker": {
        "hedge_fund": ["liquidat", "margin", "drawdown", "deleverage", "hedge fund", "leverage"],
        "etf": ["etf", "flow", "inflow", "outflow", "gbtc", "ibit"],
        "onchain": ["health factor", "aave", "compound", "maker", "defi", "tvl", "protocol"],
    },
    "etf": {
        "hedge_fund": ["liquidat", "margin", "drawdown", "leverage", "fund"],
        "market_maker": ["gamma", "delta", "hedg", "options", "vol"],
        "onchain": ["health factor", "aave", "compound", "defi"],
    },
    "onchain": {
        "hedge_fund": ["liquidat", "margin", "drawdown", "leverage", "fund", "forced"],
        "market_maker": ["gamma", "delta", "hedg", "options", "vol"],
        "etf": ["etf", "flow", "inflow", "outflow", "gbtc"],
    },
}


def _count_cross_refs(summary: AgentTypeSummary, target_type: str) -> int:
    """Count how many cross-reference keywords from target_type appear in this agent's posts."""
    keywords = CROSS_REFERENCES.get(summary.agent_type, {}).get(target_type, [])
    if not keywords:
        return 0

    all_text = " ".join(p.content.lower() for p in summary.posts if p.content)
    return sum(1 for k in keywords if k in all_text)


def _has_forced_action(summary: AgentTypeSummary) -> bool:
    """Check if this agent type is taking a forced action."""
    return summary.action in ("forced_sell", "forced_buy")


def estimate_cascade_single(parsed: ParsedSimulation) -> tuple[bool, str]:
    """
    Estimate whether a cascade occurred in a single simulation run.

    A cascade is detected when:
    1. At least one agent type takes a forced action, AND
    2. That forced action is referenced by 2+ other agent types (cross-type propagation)

    OR alternatively:
    3. 3+ agent types all mention cascade/chain reaction keywords

    Returns:
        (cascade_detected, cascade_path)
    """
    summaries = parsed.summaries

    # Check condition 1+2: forced action propagating to 2+ other types
    for src_type, src_summary in summaries.items():
        if not _has_forced_action(src_summary):
            continue

        # Count how many OTHER types reference this type's domain
        propagation_count = 0
        propagated_to = []

        for tgt_type, tgt_summary in summaries.items():
            if tgt_type == src_type:
                continue
            refs = _count_cross_refs(tgt_summary, src_type)
            if refs >= 3:  # At least 3 keyword matches = meaningful reference (raised from 2)
                propagation_count += 1
                propagated_to.append(tgt_type)

        if propagation_count >= 2:
            path = _determine_path(src_type, propagated_to)
            return True, path

    # Check condition 3: widespread cascade mentions across agent types
    types_with_cascade = 0
    forced_or_sell_types = 0
    for summary in summaries.values():
        if summary.cascade_mentions:
            types_with_cascade += 1
        if summary.action in ("forced_sell", "sell_bias", "forced_buy"):
            forced_or_sell_types += 1

    # Require 3+ types with cascade mentions AND at least 1 type with sell/forced action
    if types_with_cascade >= 3 and forced_or_sell_types >= 1:
        return True, parsed.cascade_path or "mixed"

    # LLM-detected cascade: trust if at least 1 type shows sell_bias or stronger
    if parsed.cascade_detected and forced_or_sell_types >= 1:
        return True, parsed.cascade_path

    return False, "none"


def _determine_path(source_type: str, propagated_to: list[str]) -> str:
    """Determine the cascade path based on source and targets."""
    if source_type == "hedge_fund":
        if "onchain" in propagated_to:
            return "leverage_liquidation"
        return "leverage_liquidation"
    elif source_type == "market_maker":
        return "option_expiry"
    elif source_type == "etf":
        return "etf_flow_driven"
    elif source_type == "onchain":
        if "hedge_fund" in propagated_to:
            return "leverage_liquidation"
        return "leverage_liquidation"
    return "mixed"


def estimate_cascade_multi(run_results: list[tuple[bool, str]]) -> tuple[float, str]:
    """
    Calculate Cascade Probability from multiple simulation runs.

    Cascade Probability = runs_with_cascade / total_runs

    Returns:
        (cascade_probability, dominant_cascade_path)
    """
    if not run_results:
        return 0.0, "none"

    cascade_count = sum(1 for detected, _ in run_results if detected)
    probability = cascade_count / len(run_results)

    # Dominant path = most frequent cascade path among detected cascades
    path_counts: dict[str, int] = {}
    for detected, path in run_results:
        if detected and path != "none":
            path_counts[path] = path_counts.get(path, 0) + 1

    dominant_path = max(path_counts, key=path_counts.get) if path_counts else "none"

    return probability, dominant_path
