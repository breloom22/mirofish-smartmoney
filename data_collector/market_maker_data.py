"""
Market Maker / Delta Hedger Data Collector
Sources: Deribit (options OI, IV, greeks), Binance (orderbook)
Polling: 15 min
"""

import math
from datetime import datetime, timezone
from typing import Optional

from .collector_base import CollectorBase
from . import config


class MarketMakerCollector(CollectorBase):
    """Collects options market-making and delta hedging data."""

    def __init__(self):
        super().__init__("market_maker")

    def collect(self) -> dict:
        now = datetime.now(timezone.utc)
        data = {"timestamp": now.isoformat(), "source": "market_maker"}

        options = self._get_option_summaries()
        nearest_expiry, expiry_options = self._filter_nearest_expiry(options)
        data["nearest_expiry"] = nearest_expiry

        if expiry_options:
            data["max_pain"] = self._calc_max_pain(expiry_options)
            data["pcr"] = self._calc_put_call_ratio(expiry_options)
            gamma_low, gamma_high = self._calc_gamma_concentration(expiry_options)
            data["gamma_concentration_low"] = gamma_low
            data["gamma_concentration_high"] = gamma_high
            data["iv_atm"] = self._get_atm_iv(expiry_options)
        else:
            data["max_pain"] = None
            data["pcr"] = None
            data["gamma_concentration_low"] = None
            data["gamma_concentration_high"] = None
            data["iv_atm"] = None

        data["iv_regime"] = self._classify_iv(data.get("iv_atm"))

        bid_wall, ask_wall = self._get_orderbook_walls()
        data["orderbook_bid_wall"] = bid_wall
        data["orderbook_ask_wall"] = ask_wall

        self.logger.info(
            f"Collected: expiry={data['nearest_expiry']}, max_pain={data['max_pain']}, "
            f"pcr={data['pcr']}, iv_atm={data['iv_atm']}"
        )
        return data

    def _get_option_summaries(self) -> list[dict]:
        """Get all BTC option summaries from Deribit."""
        try:
            url = config.DERIBIT_BASE + config.DERIBIT_BOOK_SUMMARY
            result = self.get(url, params={
                "currency": config.DERIBIT_CURRENCY,
                "kind": "option",
            })
            return result.get("result", [])
        except Exception as e:
            self.logger.warning(f"Deribit option summaries failed: {e}")
            return []

    def _filter_nearest_expiry(self, options: list[dict]) -> tuple[Optional[str], list[dict]]:
        """Find options for the nearest expiry date."""
        if not options:
            return None, []

        now = datetime.now(timezone.utc)
        expiry_map: dict[str, list[dict]] = {}

        for opt in options:
            name = opt.get("instrument_name", "")
            parts = name.split("-")
            if len(parts) < 4:
                continue
            expiry_str = parts[1]  # e.g. "4APR26"
            try:
                expiry_dt = datetime.strptime(expiry_str, "%d%b%y").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if expiry_dt < now:
                continue
            expiry_map.setdefault(expiry_str, []).append(opt)

        if not expiry_map:
            return None, []

        nearest = min(expiry_map.keys(), key=lambda x: datetime.strptime(x, "%d%b%y"))
        return nearest, expiry_map[nearest]

    def _parse_strike_type(self, instrument_name: str) -> tuple[Optional[float], Optional[str]]:
        """Parse strike and type (C/P) from instrument name like BTC-4APR26-85000-C."""
        parts = instrument_name.split("-")
        if len(parts) < 4:
            return None, None
        try:
            strike = float(parts[2])
            opt_type = parts[3]  # "C" or "P"
            return strike, opt_type
        except (ValueError, IndexError):
            return None, None

    def _calc_max_pain(self, options: list[dict]) -> Optional[float]:
        """
        Max Pain: the strike price at which total option holder loss is minimized.
        For each candidate strike, sum (call OI * max(0, strike - candidate))
        and (put OI * max(0, candidate - strike)).
        """
        strikes_data: dict[float, dict[str, float]] = {}

        for opt in options:
            strike, opt_type = self._parse_strike_type(opt.get("instrument_name", ""))
            if strike is None or opt_type is None:
                continue
            oi = float(opt.get("open_interest", 0))
            if strike not in strikes_data:
                strikes_data[strike] = {"call_oi": 0.0, "put_oi": 0.0}
            if opt_type == "C":
                strikes_data[strike]["call_oi"] += oi
            else:
                strikes_data[strike]["put_oi"] += oi

        if not strikes_data:
            return None

        all_strikes = sorted(strikes_data.keys())
        min_pain = float("inf")
        max_pain_strike = None

        for candidate in all_strikes:
            total_pain = 0.0
            for s, d in strikes_data.items():
                total_pain += d["call_oi"] * max(0, s - candidate)
                total_pain += d["put_oi"] * max(0, candidate - s)
            if total_pain < min_pain:
                min_pain = total_pain
                max_pain_strike = candidate

        return max_pain_strike

    def _calc_put_call_ratio(self, options: list[dict]) -> Optional[float]:
        total_put_oi = 0.0
        total_call_oi = 0.0
        for opt in options:
            _, opt_type = self._parse_strike_type(opt.get("instrument_name", ""))
            oi = float(opt.get("open_interest", 0))
            if opt_type == "P":
                total_put_oi += oi
            elif opt_type == "C":
                total_call_oi += oi
        if total_call_oi == 0:
            return None
        return total_put_oi / total_call_oi

    def _calc_gamma_concentration(self, options: list[dict]) -> tuple[Optional[float], Optional[float]]:
        """Find gamma concentration zone: top OI strikes +/- 2 strike intervals."""
        strike_oi: dict[float, float] = {}
        for opt in options:
            strike, _ = self._parse_strike_type(opt.get("instrument_name", ""))
            if strike is None:
                continue
            oi = float(opt.get("open_interest", 0))
            strike_oi[strike] = strike_oi.get(strike, 0) + oi

        if not strike_oi:
            return None, None

        sorted_strikes = sorted(strike_oi.items(), key=lambda x: x[1], reverse=True)
        top_strike = sorted_strikes[0][0]

        all_strikes = sorted(strike_oi.keys())
        if len(all_strikes) < 2:
            return top_strike, top_strike

        # Find typical strike interval
        intervals = [all_strikes[i+1] - all_strikes[i] for i in range(len(all_strikes)-1)]
        median_interval = sorted(intervals)[len(intervals)//2]

        return top_strike - 2 * median_interval, top_strike + 2 * median_interval

    def _get_atm_iv(self, options: list[dict]) -> Optional[float]:
        """Get ATM implied volatility (closest to mark_price)."""
        # Use the option with the smallest abs(strike - underlying) and type C
        best_iv = None
        min_dist = float("inf")
        for opt in options:
            strike, opt_type = self._parse_strike_type(opt.get("instrument_name", ""))
            if strike is None or opt_type != "C":
                continue
            underlying = float(opt.get("underlying_price", 0))
            if underlying == 0:
                continue
            dist = abs(strike - underlying)
            if dist < min_dist:
                min_dist = dist
                iv = opt.get("mark_iv")
                if iv is not None:
                    best_iv = float(iv)
        return best_iv

    def _classify_iv(self, iv_atm: Optional[float]) -> str:
        if iv_atm is None:
            return "unknown"
        if iv_atm > 80:
            return "high"
        elif iv_atm < 40:
            return "low"
        return "normal"

    def _get_orderbook_walls(self) -> tuple[Optional[float], Optional[float]]:
        """Find largest bid/ask walls in Binance BTC futures orderbook."""
        try:
            url = config.BINANCE_FAPI_BASE + config.BINANCE_DEPTH
            result = self.get(url, params={"symbol": config.BINANCE_SYMBOL, "limit": 20})
            bids = result.get("bids", [])
            asks = result.get("asks", [])

            bid_wall = None
            max_bid_qty = 0
            for price, qty in bids:
                q = float(qty)
                if q > max_bid_qty:
                    max_bid_qty = q
                    bid_wall = float(price)

            ask_wall = None
            max_ask_qty = 0
            for price, qty in asks:
                q = float(qty)
                if q > max_ask_qty:
                    max_ask_qty = q
                    ask_wall = float(price)

            return bid_wall, ask_wall
        except Exception as e:
            self.logger.warning(f"Orderbook fetch failed: {e}")
            return None, None
