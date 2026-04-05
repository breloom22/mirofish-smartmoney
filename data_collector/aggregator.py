"""
Data Aggregator
Combines all 4 collector outputs into a unified MarketSnapshot.
"""

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional

from .hedge_fund_data import HedgeFundCollector
from .market_maker_data import MarketMakerCollector
from .etf_data import ETFCollector
from .onchain_data import OnchainCollector


@dataclass
class MarketSnapshot:
    """Unified market data snapshot from all collectors."""
    timestamp: str = ""

    # Hedge Fund
    funding_rate: Optional[float] = None
    funding_regime: str = "unknown"
    oi_total: Optional[float] = None
    oi_change_4h_pct: Optional[float] = None
    forced_liquidations_1h: float = 0.0
    long_ratio: Optional[float] = None
    cme_basis_pct: Optional[float] = None

    # Market Maker
    nearest_expiry: Optional[str] = None
    max_pain: Optional[float] = None
    pcr: Optional[float] = None
    gamma_concentration_low: Optional[float] = None
    gamma_concentration_high: Optional[float] = None
    iv_atm: Optional[float] = None
    iv_regime: str = "unknown"
    orderbook_bid_wall: Optional[float] = None
    orderbook_ask_wall: Optional[float] = None

    # ETF
    btc_etf_net_flow_usd: Optional[float] = None
    flow_direction: str = "unknown"
    flow_streak_days: int = 0
    gbtc_premium_pct: Optional[float] = None
    is_quarter_end: bool = False

    # On-chain
    liquidation_levels: list = field(default_factory=list)
    nearest_major_liq_price: Optional[float] = None
    nearest_major_liq_volume: Optional[float] = None
    total_lending_tvl: Optional[float] = None
    tvl_change_24h_pct: Optional[float] = None
    stablecoin_depeg: bool = False
    depeg_details: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class Aggregator:
    """Aggregates data from all 4 collectors into MarketSnapshot."""

    def __init__(self):
        self.hedge_fund = HedgeFundCollector()
        self.market_maker = MarketMakerCollector()
        self.etf = ETFCollector()
        self.onchain = OnchainCollector()
        self._last_snapshot: Optional[MarketSnapshot] = None

    def collect_all(self) -> MarketSnapshot:
        """Run all collectors and merge into a single snapshot."""
        snap = MarketSnapshot(timestamp=datetime.now(timezone.utc).isoformat())

        # Hedge fund data
        hf = self._safe_collect(self.hedge_fund)
        if hf:
            snap.funding_rate = hf.get("funding_rate")
            snap.funding_regime = hf.get("funding_regime", "unknown")
            snap.oi_total = hf.get("oi_total")
            snap.oi_change_4h_pct = hf.get("oi_change_4h_pct")
            snap.forced_liquidations_1h = hf.get("forced_liquidations_1h", 0.0)
            snap.long_ratio = hf.get("long_ratio")
            snap.cme_basis_pct = hf.get("cme_basis_pct")

        # Market maker data
        mm = self._safe_collect(self.market_maker)
        if mm:
            snap.nearest_expiry = mm.get("nearest_expiry")
            snap.max_pain = mm.get("max_pain")
            snap.pcr = mm.get("pcr")
            snap.gamma_concentration_low = mm.get("gamma_concentration_low")
            snap.gamma_concentration_high = mm.get("gamma_concentration_high")
            snap.iv_atm = mm.get("iv_atm")
            snap.iv_regime = mm.get("iv_regime", "unknown")
            snap.orderbook_bid_wall = mm.get("orderbook_bid_wall")
            snap.orderbook_ask_wall = mm.get("orderbook_ask_wall")

        # ETF data
        etf = self._safe_collect(self.etf)
        if etf:
            snap.btc_etf_net_flow_usd = etf.get("btc_etf_net_flow_usd")
            snap.flow_direction = etf.get("flow_direction", "unknown")
            snap.flow_streak_days = etf.get("flow_streak_days", 0)
            snap.gbtc_premium_pct = etf.get("gbtc_premium_pct")
            snap.is_quarter_end = etf.get("is_quarter_end", False)

        # On-chain data
        oc = self._safe_collect(self.onchain)
        if oc:
            snap.liquidation_levels = oc.get("liquidation_levels", [])
            snap.nearest_major_liq_price = oc.get("nearest_major_liq_price")
            snap.nearest_major_liq_volume = oc.get("nearest_major_liq_volume")
            snap.total_lending_tvl = oc.get("total_lending_tvl")
            snap.tvl_change_24h_pct = oc.get("tvl_change_24h_pct")
            snap.stablecoin_depeg = oc.get("stablecoin_depeg", False)
            snap.depeg_details = oc.get("depeg_details", "")

        # Fill missing values from last snapshot
        if self._last_snapshot:
            snap = self._fill_missing(snap, self._last_snapshot)

        self._last_snapshot = snap
        return snap

    def _safe_collect(self, collector) -> Optional[dict]:
        try:
            return collector.collect()
        except Exception as e:
            collector.logger.error(f"Collection failed: {e}")
            return None

    def _fill_missing(self, current: MarketSnapshot, previous: MarketSnapshot) -> MarketSnapshot:
        """Fill None values in current snapshot with previous values."""
        for fld in current.__dataclass_fields__:
            if fld == "timestamp":
                continue
            val = getattr(current, fld)
            if val is None:
                prev_val = getattr(previous, fld)
                if prev_val is not None:
                    setattr(current, fld, prev_val)
        return current
