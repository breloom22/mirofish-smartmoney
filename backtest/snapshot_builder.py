"""
Snapshot Builder
Constructs a MarketSnapshot for a historical event by combining:
  1. API-fetched historical data (where available)
  2. Manual overrides from event definition (non-API fields)
  3. Category-based defaults for any remaining gaps
"""

import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data_collector.aggregator import MarketSnapshot
from backtest.events import HistoricalEvent
from backtest.historical_fetcher import fetch_historical_data

logger = logging.getLogger(__name__)


# Category-based defaults for fields that remain None after API + overrides
_CATEGORY_DEFAULTS = {
    "cascade_crash": {
        "funding_regime": "overheated",
        "forced_liquidations_1h": 50_000_000.0,
        "cme_basis_pct": -2.0,
        "flow_direction": "outflow",
        "flow_streak_days": 3,
        "is_quarter_end": False,
        "stablecoin_depeg": False,
        "depeg_details": "",
    },
    "bullish": {
        "funding_regime": "neutral",
        "forced_liquidations_1h": 5_000_000.0,
        "cme_basis_pct": 3.0,
        "flow_direction": "inflow",
        "flow_streak_days": 5,
        "is_quarter_end": False,
        "stablecoin_depeg": False,
        "depeg_details": "",
    },
    "calm": {
        "funding_regime": "neutral",
        "forced_liquidations_1h": 2_000_000.0,
        "cme_basis_pct": 1.0,
        "flow_direction": "inflow",
        "flow_streak_days": 1,
        "is_quarter_end": False,
        "stablecoin_depeg": False,
        "depeg_details": "",
    },
    "options_expiry": {
        "funding_regime": "neutral",
        "forced_liquidations_1h": 5_000_000.0,
        "cme_basis_pct": 1.5,
        "flow_direction": "inflow",
        "flow_streak_days": 1,
        "is_quarter_end": False,
        "stablecoin_depeg": False,
        "depeg_details": "",
    },
}

# Absolute fallback for any remaining None fields
_UNIVERSAL_DEFAULTS = {
    "funding_rate": 0.0001,
    "funding_regime": "neutral",
    "oi_total": 300000.0,
    "oi_change_4h_pct": 0.0,
    "forced_liquidations_1h": 5_000_000.0,
    "long_ratio": 0.5,
    "cme_basis_pct": 1.0,
    "nearest_expiry": "N/A",
    "max_pain": 50000.0,
    "pcr": 0.7,
    "gamma_concentration_low": 45000.0,
    "gamma_concentration_high": 55000.0,
    "iv_atm": 50.0,
    "iv_regime": "normal",
    "orderbook_bid_wall": 48000.0,
    "orderbook_ask_wall": 52000.0,
    "btc_etf_net_flow_usd": 0.0,
    "flow_direction": "unknown",
    "flow_streak_days": 0,
    "gbtc_premium_pct": 0.0,
    "is_quarter_end": False,
    "liquidation_levels": [],
    "nearest_major_liq_price": None,
    "nearest_major_liq_volume": None,
    "total_lending_tvl": 30.0,
    "tvl_change_24h_pct": 0.0,
    "stablecoin_depeg": False,
    "depeg_details": "",
}


def build_snapshot(event: HistoricalEvent, fetch_api: bool = True) -> MarketSnapshot:
    """Build a MarketSnapshot for a historical event.

    Args:
        event: Historical event definition with manual overrides
        fetch_api: If True, attempt to fetch historical data from APIs

    Returns:
        Complete MarketSnapshot ready for seed document generation
    """
    snap = MarketSnapshot(timestamp=event.timestamp_utc)

    # Phase 1: Fetch available historical data from APIs
    if fetch_api:
        try:
            fetched = fetch_historical_data(event.timestamp_utc)
            for field_name, value in fetched.items():
                if value is not None and hasattr(snap, field_name):
                    setattr(snap, field_name, value)
            logger.info(f"  API: {len(fetched)} fields fetched")
        except Exception as e:
            logger.warning(f"  API fetch failed: {e}")

    # Phase 2: Apply manual overrides (take priority over API data)
    override_count = 0
    for field_name, value in event.manual_overrides.items():
        if hasattr(snap, field_name):
            setattr(snap, field_name, value)
            override_count += 1
    logger.info(f"  Manual: {override_count} overrides applied")

    # Phase 3: Fill remaining None fields with category-based defaults
    cat_defaults = _CATEGORY_DEFAULTS.get(event.category, {})
    fill_count = 0
    for field_name in snap.__dataclass_fields__:
        if field_name == "timestamp":
            continue
        val = getattr(snap, field_name)
        if val is None:
            # Try category default first, then universal default
            default = cat_defaults.get(field_name, _UNIVERSAL_DEFAULTS.get(field_name))
            if default is not None:
                setattr(snap, field_name, default)
                fill_count += 1

    logger.info(f"  Defaults: {fill_count} fields filled")

    # Derive funding_regime if not already set properly
    if snap.funding_rate is not None and snap.funding_regime == "unknown":
        if snap.funding_rate > 0.0003:
            snap.funding_regime = "overheated"
        elif snap.funding_rate < -0.0001:
            snap.funding_regime = "overcooled"
        else:
            snap.funding_regime = "neutral"

    return snap
