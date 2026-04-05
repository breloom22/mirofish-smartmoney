"""
Regime Classifier
Converts numeric market data into categorical regimes for seed document generation.
"""

from dataclasses import dataclass
from typing import Optional
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from data_collector.aggregator import MarketSnapshot


@dataclass
class MarketRegimes:
    """Classified regimes derived from MarketSnapshot."""
    funding: str = "unknown"        # overheated | neutral | overcooled
    iv: str = "unknown"             # high | normal | low
    flow: str = "unknown"           # heavy_inflow | heavy_outflow | mixed
    oi: str = "unknown"             # rapid_buildup | rapid_unwind | stable
    gamma: str = "unknown"          # negative (trend-amplifying) | positive (mean-reverting)
    leverage: str = "unknown"       # high | normal | low


def classify(snapshot: MarketSnapshot) -> MarketRegimes:
    """Classify all market regimes from a snapshot."""
    return MarketRegimes(
        funding=_classify_funding(snapshot.funding_rate),
        iv=_classify_iv(snapshot.iv_atm),
        flow=_classify_flow(snapshot.flow_direction, snapshot.flow_streak_days, snapshot.btc_etf_net_flow_usd),
        oi=_classify_oi(snapshot.oi_change_4h_pct),
        gamma=_classify_gamma(snapshot.pcr, snapshot.iv_atm),
        leverage=_classify_leverage(snapshot.long_ratio, snapshot.funding_rate),
    )


def _classify_funding(rate: Optional[float]) -> str:
    if rate is None:
        return "unknown"
    if rate > 0.0003:
        return "overheated"
    elif rate < -0.0001:
        return "overcooled"
    return "neutral"


def _classify_iv(iv_atm: Optional[float]) -> str:
    if iv_atm is None:
        return "unknown"
    if iv_atm > 80:
        return "high"
    elif iv_atm < 40:
        return "low"
    return "normal"


def _classify_flow(direction: str, streak: int, flow_usd: Optional[float]) -> str:
    if flow_usd is None:
        return "unknown"
    cumulative = abs(flow_usd) * streak  # rough approximation
    if streak >= 3 and cumulative > 300:
        if direction == "outflow":
            return "heavy_outflow"
        elif direction == "inflow":
            return "heavy_inflow"
    return "mixed"


def _classify_oi(oi_change_4h_pct: Optional[float]) -> str:
    if oi_change_4h_pct is None:
        return "unknown"
    if oi_change_4h_pct > 5:
        return "rapid_buildup"
    elif oi_change_4h_pct < -5:
        return "rapid_unwind"
    return "stable"


def _classify_gamma(pcr: Optional[float], iv: Optional[float]) -> str:
    """Rough gamma regime estimation.
    High PCR + high IV suggests MMs are net short gamma (trend-amplifying).
    Low PCR + low IV suggests MMs are net long gamma (mean-reverting).
    """
    if pcr is None:
        return "unknown"
    if pcr > 1.0:
        return "negative"  # lots of puts -> MMs short gamma
    elif pcr < 0.6:
        return "positive"  # calls dominate -> MMs long gamma
    return "neutral"


def _classify_leverage(long_ratio: Optional[float], funding: Optional[float]) -> str:
    """Rough leverage regime from L/S ratio + funding."""
    if long_ratio is None:
        return "unknown"
    if long_ratio > 0.65 and funding and funding > 0.0002:
        return "high"
    elif long_ratio < 0.45:
        return "low"
    return "normal"
