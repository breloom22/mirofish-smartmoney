"""
Direction Scorer
Calculates Direction Score [-1.0 ~ +1.0] from parsed agent behaviors.

Weights (Design Doc Section 6.1):
  - Hedge Fund: 0.35 (largest market impact from forced liquidations)
  - Market Maker: 0.25 (volatility amplification via gamma hedging)
  - On-chain: 0.25 (liquidation cascades)
  - ETF: 0.15 (daily frequency, lower immediate impact)
"""

from .report_parser import ParsedSimulation

# Agent type weights for direction score
WEIGHTS = {
    "hedge_fund": 0.35,
    "market_maker": 0.25,
    "onchain": 0.25,
    "etf": 0.15,
}

# Action to score mapping
ACTION_SCORES = {
    "forced_sell": -1.0,
    "sell_bias": -0.5,
    "neutral": 0.0,
    "buy_bias": 0.5,
    "forced_buy": 1.0,
}

# Magnitude multiplier (scales the action score)
MAGNITUDE_MULTIPLIER = {
    "high": 1.0,
    "medium": 0.7,
    "low": 0.4,
    "none": 0.2,
}


def score_direction(parsed: ParsedSimulation) -> float:
    """
    Calculate Direction Score from parsed simulation.

    Direction Score = sum(action_score * magnitude_mult * weight) for each agent type.
    Clamped to [-1.0, 1.0].

    Returns:
        float in [-1.0, 1.0]
    """
    total = 0.0

    for atype, weight in WEIGHTS.items():
        summary = parsed.summaries.get(atype)
        if not summary:
            continue

        action_score = ACTION_SCORES.get(summary.action, 0.0)
        mag_mult = MAGNITUDE_MULTIPLIER.get(summary.magnitude, 0.2)

        total += action_score * mag_mult * weight

    # Clamp to [-1, 1]
    return max(-1.0, min(1.0, total))
