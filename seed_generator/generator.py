"""
Seed Document Generator
Converts MarketSnapshot + regime classification into a text seed document
for MiroFish GraphRAG consumption.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jinja2 import Template

from data_collector.aggregator import MarketSnapshot
from seed_generator.regime_classifier import classify, MarketRegimes
from seed_generator import templates


def _fmt(val, decimals=2, default="N/A"):
    if val is None:
        return default
    if isinstance(val, float):
        return f"{val:.{decimals}f}"
    return str(val)


def _fmt_large(val, default="N/A"):
    """Format large numbers with comma separators."""
    if val is None:
        return default
    if isinstance(val, float):
        return f"{val:,.0f}"
    return str(val)


def generate_seed_document(snapshot: MarketSnapshot) -> str:
    """Generate a complete seed document from a MarketSnapshot."""
    regimes = classify(snapshot)

    context = _build_context(snapshot, regimes)

    section1 = Template(templates.SECTION_1_MARKET_STATUS).render(**context)
    section2 = Template(templates.SECTION_2_STRUCTURE_MAP).render(**context)
    section3 = templates.SECTION_3_QUESTION

    return f"{section1}\n---\n{section2}\n---\n{section3}"


def _build_context(snapshot: MarketSnapshot, regimes: MarketRegimes) -> dict:
    """Build template rendering context from snapshot + regimes."""
    return {
        "timestamp": snapshot.timestamp,
        "regimes": regimes,

        # Hedge fund
        "funding_rate_display": _fmt(snapshot.funding_rate, 6),
        "oi_display": _fmt_large(snapshot.oi_total),
        "oi_change_4h_pct": _fmt(snapshot.oi_change_4h_pct, 2) if snapshot.oi_change_4h_pct else None,
        "long_ratio_display": _fmt(snapshot.long_ratio, 4),
        "liq_display": _fmt_large(snapshot.forced_liquidations_1h),
        "cme_basis_pct": _fmt(snapshot.cme_basis_pct, 2) if snapshot.cme_basis_pct else None,

        # Market maker
        "nearest_expiry": snapshot.nearest_expiry,
        "max_pain_display": _fmt_large(snapshot.max_pain),
        "pcr_display": _fmt(snapshot.pcr, 3),
        "iv_atm_display": _fmt(snapshot.iv_atm, 2),
        "gamma_low_display": _fmt_large(snapshot.gamma_concentration_low),
        "gamma_high_display": _fmt_large(snapshot.gamma_concentration_high),
        "bid_wall_display": _fmt_large(snapshot.orderbook_bid_wall),
        "ask_wall_display": _fmt_large(snapshot.orderbook_ask_wall),

        # ETF
        "flow_display": _fmt(snapshot.btc_etf_net_flow_usd, 2),
        "flow_direction": snapshot.flow_direction,
        "flow_streak_days": snapshot.flow_streak_days,
        "gbtc_premium_pct": _fmt(snapshot.gbtc_premium_pct, 2) if snapshot.gbtc_premium_pct else None,
        "is_quarter_end": snapshot.is_quarter_end,

        # On-chain
        "tvl_display": _fmt(snapshot.total_lending_tvl, 2),
        "tvl_change_24h_pct": _fmt(snapshot.tvl_change_24h_pct, 2) if snapshot.tvl_change_24h_pct else None,
        "nearest_major_liq_price": _fmt_large(snapshot.nearest_major_liq_price) if snapshot.nearest_major_liq_price else None,
        "nearest_major_liq_volume": _fmt(snapshot.nearest_major_liq_volume, 1) if snapshot.nearest_major_liq_volume else None,
        "stablecoin_depeg": snapshot.stablecoin_depeg,
        "depeg_details": snapshot.depeg_details,
    }
