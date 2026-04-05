"""
ETF Data Collector
Sources: SoSoValue (BTC ETF flow scraping), yfinance (GBTC premium)
Polling: ETF flow daily, GBTC premium hourly
"""

import re
from datetime import datetime, timezone
from typing import Optional

from .collector_base import CollectorBase
from . import config


class ETFCollector(CollectorBase):
    """Collects BTC ETF flow data and GBTC premium."""

    def __init__(self):
        super().__init__("etf")
        self._flow_history: list[dict] = []  # track streak

    def collect(self) -> dict:
        now = datetime.now(timezone.utc)
        data = {"timestamp": now.isoformat(), "source": "etf"}

        flow = self._get_etf_flow()
        data["btc_etf_net_flow_usd"] = flow
        data["flow_direction"] = self._classify_flow(flow)
        data["flow_streak_days"] = self._calc_streak(flow)

        data["gbtc_premium_pct"] = self._get_gbtc_premium()

        data["is_quarter_end"] = self._is_quarter_end(now)

        self.logger.info(
            f"Collected: flow={data['btc_etf_net_flow_usd']}M, "
            f"direction={data['flow_direction']}, streak={data['flow_streak_days']}, "
            f"gbtc_premium={data['gbtc_premium_pct']}"
        )
        return data

    def _get_etf_flow(self) -> Optional[float]:
        """Scrape total BTC ETF net flow from SoSoValue or Farside fallback.
        Returns value in millions USD."""
        flow = self._scrape_sosovalue()
        if flow is not None:
            return flow
        self.logger.info("SoSoValue failed, trying Farside fallback")
        return self._scrape_farside()

    def _scrape_sosovalue(self) -> Optional[float]:
        """Scrape SoSoValue BTC ETF page for total daily net flow."""
        try:
            html = self.get_text(config.SOSOVALUE_URL)
            # Look for total net flow pattern in the page
            # SoSoValue typically shows "Total Net Flow" with a dollar amount
            # This is fragile and may need updating if site structure changes
            patterns = [
                r'Total\s*Net\s*(?:In)?flow[^$]*\$\s*([-+]?[\d,.]+)\s*[MB]',
                r'totalNetflow["\s:]+\s*([-+]?[\d,.]+)',
                r'"netFlow"\s*:\s*([-+]?[\d,.]+)',
            ]
            for pat in patterns:
                match = re.search(pat, html, re.IGNORECASE)
                if match:
                    val_str = match.group(1).replace(",", "")
                    return float(val_str)
            self.logger.warning("SoSoValue: no matching pattern found in HTML")
            return None
        except Exception as e:
            self.logger.warning(f"SoSoValue scraping failed: {e}")
            return None

    def _scrape_farside(self) -> Optional[float]:
        """Fallback: scrape Farside Investors BTC ETF page."""
        try:
            html = self.get_text(config.FARSIDE_URL)
            # Farside shows daily flow in a table; get the latest total row
            # Look for "Total" row pattern
            patterns = [
                r'Total.*?<td[^>]*>([-+]?[\d,.]+)</td>',
                r'"total"[^}]*"value"\s*:\s*([-+]?[\d,.]+)',
            ]
            for pat in patterns:
                match = re.search(pat, html, re.IGNORECASE | re.DOTALL)
                if match:
                    val_str = match.group(1).replace(",", "")
                    return float(val_str)
            self.logger.warning("Farside: no matching pattern found")
            return None
        except Exception as e:
            self.logger.warning(f"Farside scraping failed: {e}")
            return None

    def _classify_flow(self, flow: Optional[float]) -> str:
        if flow is None:
            return "unknown"
        return "inflow" if flow > 0 else "outflow"

    def _calc_streak(self, flow: Optional[float]) -> int:
        """Track consecutive inflow/outflow days."""
        if flow is None:
            return 0

        direction = "inflow" if flow > 0 else "outflow"
        self._flow_history.append({"direction": direction, "value": flow})

        # Keep max 30 days
        self._flow_history = self._flow_history[-30:]

        streak = 0
        for entry in reversed(self._flow_history):
            if entry["direction"] == direction:
                streak += 1
            else:
                break
        return streak

    def _get_gbtc_premium(self) -> Optional[float]:
        """GBTC price vs BTC spot → premium/discount (%)."""
        try:
            import yfinance as yf
            gbtc = yf.Ticker(config.GBTC_TICKER)
            btc = yf.Ticker(config.BTC_SPOT_TICKER)

            gbtc_price = gbtc.fast_info.get("lastPrice") or gbtc.info.get("regularMarketPrice")
            btc_price = btc.fast_info.get("lastPrice") or btc.info.get("regularMarketPrice")

            if not gbtc_price or not btc_price or btc_price == 0:
                return None

            # GBTC holds ~0.00089 BTC per share (approximate, adjust as needed)
            # NAV per share ≈ btc_price * shares_per_btc_ratio
            # For simplicity, use the known ratio from GBTC SEC filings
            btc_per_share = 0.00089
            nav = btc_price * btc_per_share
            if nav == 0:
                return None
            return ((gbtc_price - nav) / nav) * 100.0
        except Exception as e:
            self.logger.warning(f"GBTC premium calc failed: {e}")
            return None

    def _is_quarter_end(self, now: datetime) -> bool:
        """Check if within 10 business days of quarter end."""
        month = now.month
        if month in (3, 6, 9, 12):
            # Rough check: last 15 calendar days of quarter-end month
            return now.day >= 15
        return False
