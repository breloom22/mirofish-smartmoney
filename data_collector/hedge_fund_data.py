"""
Hedge Fund Data Collector
Sources: Binance Futures API (funding rate, OI, liquidations, L/S ratio), yfinance (CME basis)
Polling: 5 min
"""

from datetime import datetime, timezone
from typing import Optional

from .collector_base import CollectorBase
from . import config


class HedgeFundCollector(CollectorBase):
    """Collects hedge-fund-relevant derivatives data from Binance FAPI."""

    def __init__(self):
        super().__init__("hedge_fund")
        self._oi_history: list[tuple[datetime, float]] = []  # for 4h change calc

    def collect(self) -> dict:
        now = datetime.now(timezone.utc)
        data = {"timestamp": now.isoformat(), "source": "hedge_fund"}

        funding = self._get_funding_rate()
        data["funding_rate"] = funding
        data["funding_regime"] = self._classify_funding(funding)

        oi = self._get_open_interest()
        data["oi_total"] = oi
        data["oi_change_4h_pct"] = self._calc_oi_change_4h(now, oi)

        data["forced_liquidations_1h"] = self._get_forced_liquidations()

        data["long_ratio"] = self._get_long_short_ratio()

        data["cme_basis_pct"] = self._get_cme_basis()

        self.logger.info(
            f"Collected: funding={data['funding_rate']}, OI={data['oi_total']:.0f}, "
            f"liq_1h={data['forced_liquidations_1h']:.0f}, L/S={data['long_ratio']:.3f}"
        )
        return data

    def _get_funding_rate(self) -> Optional[float]:
        try:
            url = config.BINANCE_FAPI_BASE + config.BINANCE_FUNDING_RATE
            result = self.get(url, params={"symbol": config.BINANCE_SYMBOL, "limit": 1})
            if result and len(result) > 0:
                return float(result[-1]["fundingRate"])
        except Exception as e:
            self.logger.warning(f"Funding rate fetch failed: {e}")
        return None

    def _classify_funding(self, rate: Optional[float]) -> str:
        if rate is None:
            return "unknown"
        if rate > 0.0003:
            return "overheated"
        elif rate < -0.0001:
            return "overcooled"
        return "neutral"

    def _get_open_interest(self) -> Optional[float]:
        try:
            url = config.BINANCE_FAPI_BASE + config.BINANCE_OPEN_INTEREST
            result = self.get(url, params={"symbol": config.BINANCE_SYMBOL})
            return float(result["openInterest"])
        except Exception as e:
            self.logger.warning(f"OI fetch failed: {e}")
        return None

    def _calc_oi_change_4h(self, now: datetime, current_oi: Optional[float]) -> Optional[float]:
        if current_oi is None:
            return None

        self._oi_history.append((now, current_oi))

        # Keep only last 6 hours of history
        cutoff = now.timestamp() - 6 * 3600
        self._oi_history = [(t, v) for t, v in self._oi_history if t.timestamp() > cutoff]

        # Find value ~4h ago
        target_ts = now.timestamp() - 4 * 3600
        past_oi = None
        for t, v in self._oi_history:
            if t.timestamp() <= target_ts:
                past_oi = v
        if past_oi and past_oi > 0:
            return ((current_oi - past_oi) / past_oi) * 100.0
        return None

    def _get_forced_liquidations(self) -> float:
        """Get total forced liquidation volume in last 1 hour (USDT)."""
        try:
            url = config.BINANCE_FAPI_BASE + config.BINANCE_FORCE_ORDERS
            result = self.get(url, params={"symbol": config.BINANCE_SYMBOL, "limit": 100})
            if not result:
                return 0.0

            now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
            one_hour_ago = now_ms - 3600 * 1000
            total = 0.0
            for order in result:
                if int(order.get("time", 0)) >= one_hour_ago:
                    qty = float(order.get("executedQty", 0))
                    price = float(order.get("averagePrice", 0))
                    total += qty * price
            return total
        except Exception as e:
            self.logger.warning(f"Liquidation fetch failed: {e}")
            return 0.0

    def _get_long_short_ratio(self) -> Optional[float]:
        try:
            url = config.BINANCE_FAPI_BASE + config.BINANCE_LONG_SHORT_RATIO
            result = self.get(url, params={
                "symbol": config.BINANCE_SYMBOL,
                "period": "5m",
                "limit": 1,
            })
            if result and len(result) > 0:
                return float(result[-1]["longAccount"])
        except Exception as e:
            self.logger.warning(f"L/S ratio fetch failed: {e}")
        return None

    def _get_cme_basis(self) -> Optional[float]:
        """CME BTC futures basis vs spot (%)."""
        try:
            import yfinance as yf
            spot = yf.Ticker(config.BTC_SPOT_TICKER)
            futures = yf.Ticker(config.BTC_FUTURES_TICKER)
            spot_price = spot.fast_info.get("lastPrice") or spot.info.get("regularMarketPrice")
            futures_price = futures.fast_info.get("lastPrice") or futures.info.get("regularMarketPrice")
            if spot_price and futures_price and spot_price > 0:
                return ((futures_price - spot_price) / spot_price) * 100.0
        except Exception as e:
            self.logger.warning(f"CME basis fetch failed: {e}")
        return None
