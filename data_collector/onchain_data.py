"""
On-chain / DeFi Data Collector
Sources: DeFiLlama (liquidations, TVL), CoinGecko (stablecoin peg)
Polling: 15 min (DeFiLlama), 5 min (CoinGecko stablecoins)
"""

from datetime import datetime, timezone
from typing import Optional

from .collector_base import CollectorBase
from . import config


class OnchainCollector(CollectorBase):
    """Collects on-chain DeFi data: liquidation levels, TVL, stablecoin health."""

    def __init__(self):
        super().__init__("onchain")
        self._prev_tvl: Optional[float] = None

    def collect(self) -> dict:
        now = datetime.now(timezone.utc)
        data = {"timestamp": now.isoformat(), "source": "onchain"}

        liq_data = self._get_liquidation_levels()
        data["liquidation_levels"] = liq_data.get("levels", [])
        data["nearest_major_liq_price"] = liq_data.get("nearest_price")
        data["nearest_major_liq_volume"] = liq_data.get("nearest_volume")

        tvl, tvl_change = self._get_lending_tvl()
        data["total_lending_tvl"] = tvl
        data["tvl_change_24h_pct"] = tvl_change

        depeg, details = self._check_stablecoin_depeg()
        data["stablecoin_depeg"] = depeg
        data["depeg_details"] = details

        self.logger.info(
            f"Collected: nearest_liq={data['nearest_major_liq_price']}, "
            f"tvl={data['total_lending_tvl']}, depeg={data['stablecoin_depeg']}"
        )
        return data

    def _get_liquidation_levels(self) -> dict:
        """Get liquidation level clusters from DeFiLlama."""
        result = {"levels": [], "nearest_price": None, "nearest_volume": None}
        try:
            data = self.get(config.DEFILLAMA_LIQUIDATIONS)

            # DeFiLlama returns liquidation data by protocol with price levels
            # Structure varies; adapt to actual response format
            if isinstance(data, dict):
                chart_data = data.get("chartDataMap", {})
                # Aggregate across protocols
                price_volume: dict[float, float] = {}
                for protocol_name, entries in chart_data.items():
                    if isinstance(entries, list):
                        for entry in entries:
                            price = entry.get("price") or entry.get("totalLiquidable")
                            volume = entry.get("amount") or entry.get("totalLiquidable", 0)
                            if price and volume:
                                p = float(price)
                                price_volume[p] = price_volume.get(p, 0) + float(volume)

                if not price_volume:
                    # Try alternative structure
                    protocols = data.get("protocols", [])
                    for proto in protocols:
                        for liq in proto.get("liquidations", []):
                            p = float(liq.get("price", 0))
                            v = float(liq.get("amount", 0))
                            if p > 0:
                                price_volume[p] = price_volume.get(p, 0) + v

                # Sort by volume, get top clusters
                sorted_levels = sorted(price_volume.items(), key=lambda x: x[1], reverse=True)
                result["levels"] = [
                    {"price": p, "volume_usd": v} for p, v in sorted_levels[:10]
                ]

                # Find nearest to current price (approximate using BTC price)
                if sorted_levels:
                    btc_price = self._get_btc_price_approx()
                    if btc_price:
                        nearest = min(sorted_levels, key=lambda x: abs(x[0] - btc_price))
                        result["nearest_price"] = nearest[0]
                        result["nearest_volume"] = nearest[1]

        except Exception as e:
            self.logger.warning(f"DeFiLlama liquidation fetch failed: {e}")
        return result

    def _get_btc_price_approx(self) -> Optional[float]:
        """Quick BTC price from CoinGecko for reference."""
        try:
            data = self.get(config.COINGECKO_STABLECOIN_URL, params={
                "ids": "bitcoin",
                "vs_currencies": "usd",
            })
            return data.get("bitcoin", {}).get("usd")
        except Exception:
            return None

    def _get_lending_tvl(self) -> tuple[Optional[float], Optional[float]]:
        """Get total lending protocol TVL from DeFiLlama."""
        try:
            protocols = self.get(config.DEFILLAMA_PROTOCOLS)

            lending_tvl = 0.0
            lending_tvl_prev = 0.0
            lending_categories = {"Lending", "CDP", "Lending/Borrowing"}

            for proto in protocols:
                category = proto.get("category", "")
                if category in lending_categories:
                    tvl = float(proto.get("tvl", 0) or 0)
                    change = float(proto.get("change_1d", 0) or 0)
                    lending_tvl += tvl
                    if change != 0 and tvl > 0:
                        prev = tvl / (1 + change / 100)
                        lending_tvl_prev += prev
                    else:
                        lending_tvl_prev += tvl

            # Convert to billions
            tvl_b = lending_tvl / 1e9 if lending_tvl else None
            tvl_change = None
            if lending_tvl_prev > 0:
                tvl_change = ((lending_tvl - lending_tvl_prev) / lending_tvl_prev) * 100

            return tvl_b, tvl_change
        except Exception as e:
            self.logger.warning(f"DeFiLlama TVL fetch failed: {e}")
            return None, None

    def _check_stablecoin_depeg(self) -> tuple[bool, str]:
        """Check if major stablecoins are depegged (>0.5% from $1.00)."""
        try:
            data = self.get(config.COINGECKO_STABLECOIN_URL, params={
                "ids": config.COINGECKO_STABLE_IDS,
                "vs_currencies": "usd",
            })

            depeg_found = False
            details = []
            name_map = {"tether": "USDT", "usd-coin": "USDC", "dai": "DAI"}

            for coin_id, name in name_map.items():
                price = data.get(coin_id, {}).get("usd")
                if price is None:
                    continue
                deviation = abs(price - 1.0)
                if deviation > config.STABLECOIN_DEPEG_THRESHOLD:
                    depeg_found = True
                    details.append(f"{name} {price:.4f}")

            return depeg_found, ", ".join(details) if details else ""
        except Exception as e:
            self.logger.warning(f"Stablecoin depeg check failed: {e}")
            return False, ""
