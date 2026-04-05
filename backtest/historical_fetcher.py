"""
Historical Data Fetcher
Fetches past market data from free APIs that support historical queries.

Supported:
  - Binance: funding rate, OI history, long/short ratio
  - CoinGecko: BTC price history
  - DeFiLlama: TVL history

All responses are cached in backtest/cache/ to avoid burning rate limits.
"""

import json
import logging
import os
import time
from datetime import datetime, timezone, timedelta
from typing import Optional

import requests

logger = logging.getLogger(__name__)

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")
os.makedirs(CACHE_DIR, exist_ok=True)

BINANCE_FAPI = "https://fapi.binance.com"
COINGECKO_API = "https://api.coingecko.com/api/v3"
DEFILLAMA_API = "https://api.llama.fi"

_HEADERS = {"User-Agent": "MiroFish-SmartMoney-Backtest/1.0"}
_TIMEOUT = 30


# ── Caching ──────────────────────────────────────────────────────────────────

def _cache_key(api: str, date: str, extra: str = "") -> str:
    safe_date = date.replace(":", "").replace("+", "")[:10]
    suffix = f"_{extra}" if extra else ""
    return os.path.join(CACHE_DIR, f"{api}_{safe_date}{suffix}.json")


def _read_cache(path: str) -> Optional[dict]:
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return None


def _write_cache(path: str, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _ts_ms(iso_str: str) -> int:
    """Convert ISO timestamp to milliseconds."""
    dt = datetime.fromisoformat(iso_str)
    return int(dt.timestamp() * 1000)


def _get_json(url: str, params: dict = None, delay: float = 1.0) -> Optional[dict]:
    """HTTP GET with rate limit delay."""
    try:
        time.sleep(delay)
        resp = requests.get(url, params=params, headers=_HEADERS, timeout=_TIMEOUT)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        logger.warning(f"HTTP error: {url} — {e}")
        return None


# ── Binance Fetchers ─────────────────────────────────────────────────────────

def fetch_funding_rate(timestamp_utc: str, symbol: str = "BTCUSDT") -> Optional[float]:
    """Fetch historical funding rate closest to timestamp."""
    cache = _cache_key("binance_funding", timestamp_utc)
    cached = _read_cache(cache)
    if cached is not None:
        return cached.get("funding_rate")

    ts = _ts_ms(timestamp_utc)
    # Query 24h window around event
    params = {
        "symbol": symbol,
        "startTime": ts - 24 * 3600 * 1000,
        "endTime": ts + 8 * 3600 * 1000,
        "limit": 100,
    }
    data = _get_json(f"{BINANCE_FAPI}/fapi/v1/fundingRate", params)
    if not data:
        return None

    # Find closest to target timestamp
    best = min(data, key=lambda x: abs(int(x["fundingTime"]) - ts))
    rate = float(best["fundingRate"])

    _write_cache(cache, {"funding_rate": rate, "raw": best})
    return rate


def fetch_oi_history(timestamp_utc: str, symbol: str = "BTCUSDT") -> tuple[Optional[float], Optional[float]]:
    """Fetch historical OI and 4h change. Returns (oi_total, oi_change_4h_pct)."""
    cache = _cache_key("binance_oi", timestamp_utc)
    cached = _read_cache(cache)
    if cached is not None:
        return cached.get("oi_total"), cached.get("oi_change_4h_pct")

    ts = _ts_ms(timestamp_utc)
    params = {
        "symbol": symbol,
        "period": "1h",
        "startTime": ts - 6 * 3600 * 1000,
        "endTime": ts + 1 * 3600 * 1000,
        "limit": 10,
    }
    data = _get_json(f"{BINANCE_FAPI}/futures/data/openInterestHist", params)
    if not data:
        return None, None

    # Find closest entry
    best = min(data, key=lambda x: abs(int(x["timestamp"]) - ts))
    oi_total = float(best["sumOpenInterest"])

    # 4h change: find entry ~4h before
    target_4h_ago = ts - 4 * 3600 * 1000
    entries_before = [d for d in data if int(d["timestamp"]) <= target_4h_ago]
    oi_change_4h = None
    if entries_before:
        old_oi = float(entries_before[-1]["sumOpenInterest"])
        if old_oi > 0:
            oi_change_4h = ((oi_total - old_oi) / old_oi) * 100

    result = {"oi_total": oi_total, "oi_change_4h_pct": oi_change_4h}
    _write_cache(cache, result)
    return oi_total, oi_change_4h


def fetch_long_short_ratio(timestamp_utc: str, symbol: str = "BTCUSDT") -> Optional[float]:
    """Fetch historical global long/short account ratio."""
    cache = _cache_key("binance_ls", timestamp_utc)
    cached = _read_cache(cache)
    if cached is not None:
        return cached.get("long_ratio")

    ts = _ts_ms(timestamp_utc)
    params = {
        "symbol": symbol,
        "period": "1h",
        "startTime": ts - 2 * 3600 * 1000,
        "endTime": ts + 1 * 3600 * 1000,
        "limit": 5,
    }
    data = _get_json(f"{BINANCE_FAPI}/futures/data/globalLongShortAccountRatio", params)
    if not data:
        return None

    best = min(data, key=lambda x: abs(int(x["timestamp"]) - ts))
    ratio = float(best["longAccount"])

    _write_cache(cache, {"long_ratio": ratio, "raw": best})
    return ratio


# ── CoinGecko Fetchers ───────────────────────────────────────────────────────

def fetch_btc_price(timestamp_utc: str) -> Optional[float]:
    """Fetch BTC price closest to timestamp."""
    cache = _cache_key("coingecko_price", timestamp_utc)
    cached = _read_cache(cache)
    if cached is not None:
        return cached.get("price")

    dt = datetime.fromisoformat(timestamp_utc)
    ts = int(dt.timestamp())

    params = {
        "vs_currency": "usd",
        "from": ts - 3600,
        "to": ts + 3600,
    }
    data = _get_json(
        f"{COINGECKO_API}/coins/bitcoin/market_chart/range",
        params, delay=2.0,
    )
    if not data or "prices" not in data or not data["prices"]:
        return None

    # Find closest price
    target_ms = ts * 1000
    best = min(data["prices"], key=lambda x: abs(x[0] - target_ms))
    price = best[1]

    _write_cache(cache, {"price": price, "timestamp_ms": best[0]})
    return price


def fetch_btc_price_range(timestamp_utc: str, hours_after: int = 48) -> dict:
    """Fetch BTC prices at event, +24h, +48h. Returns dict with keys."""
    cache = _cache_key("coingecko_range", timestamp_utc)
    cached = _read_cache(cache)
    if cached is not None:
        return cached

    dt = datetime.fromisoformat(timestamp_utc)
    ts = int(dt.timestamp())

    params = {
        "vs_currency": "usd",
        "from": ts - 3600,
        "to": ts + hours_after * 3600 + 3600,
    }
    data = _get_json(
        f"{COINGECKO_API}/coins/bitcoin/market_chart/range",
        params, delay=2.0,
    )
    if not data or "prices" not in data or not data["prices"]:
        return {}

    prices = data["prices"]
    target_ms = ts * 1000

    def _closest(target):
        return min(prices, key=lambda x: abs(x[0] - target))[1]

    result = {
        "at_event": _closest(target_ms),
        "after_24h": _closest(target_ms + 24 * 3600 * 1000),
        "after_48h": _closest(target_ms + 48 * 3600 * 1000),
    }

    # Max drawdown within 48h
    event_price = result["at_event"]
    min_price = min(p[1] for p in prices if p[0] >= target_ms)
    result["max_drawdown_pct"] = ((event_price - min_price) / event_price) * 100

    _write_cache(cache, result)
    return result


# ── DeFiLlama Fetchers ───────────────────────────────────────────────────────

def fetch_tvl_history(timestamp_utc: str) -> tuple[Optional[float], Optional[float]]:
    """Fetch total lending TVL near timestamp. Returns (tvl_billions, tvl_change_24h_pct)."""
    cache = _cache_key("defillama_tvl", timestamp_utc)
    cached = _read_cache(cache)
    if cached is not None:
        return cached.get("tvl_billions"), cached.get("tvl_change_24h_pct")

    dt = datetime.fromisoformat(timestamp_utc)
    target_ts = int(dt.timestamp())

    # Fetch Aave TVL history (largest lending protocol, proxy for total)
    data = _get_json(f"{DEFILLAMA_API}/protocol/aave", delay=1.0)
    if not data or "tvl" not in data:
        return None, None

    tvl_series = data["tvl"]  # list of {"date": unix_ts, "totalLiquidityUSD": float}
    if not tvl_series:
        return None, None

    # Find closest entry
    best = min(tvl_series, key=lambda x: abs(x["date"] - target_ts))
    tvl = best["totalLiquidityUSD"]

    # Find entry ~1 day before
    day_ago_ts = target_ts - 86400
    prev_entries = [e for e in tvl_series if e["date"] <= day_ago_ts]
    tvl_change = None
    if prev_entries:
        prev_tvl = prev_entries[-1]["totalLiquidityUSD"]
        if prev_tvl > 0:
            tvl_change = ((tvl - prev_tvl) / prev_tvl) * 100

    # Aave is ~30-40% of total lending TVL; multiply by ~3 for estimate
    tvl_billions = (tvl * 3) / 1e9

    result = {"tvl_billions": round(tvl_billions, 2), "tvl_change_24h_pct": round(tvl_change, 2) if tvl_change else None}
    _write_cache(cache, result)
    return tvl_billions, tvl_change


# ── Aggregated Fetch ─────────────────────────────────────────────────────────

def fetch_historical_data(timestamp_utc: str) -> dict:
    """Fetch all available historical data for a timestamp.

    Returns dict of MarketSnapshot field names to values.
    Fields that couldn't be fetched are omitted.
    """
    result = {}

    # Binance data
    funding = fetch_funding_rate(timestamp_utc)
    if funding is not None:
        result["funding_rate"] = funding

    oi, oi_change = fetch_oi_history(timestamp_utc)
    if oi is not None:
        result["oi_total"] = oi
    if oi_change is not None:
        result["oi_change_4h_pct"] = oi_change

    ls_ratio = fetch_long_short_ratio(timestamp_utc)
    if ls_ratio is not None:
        result["long_ratio"] = ls_ratio

    # DeFiLlama TVL
    tvl, tvl_change = fetch_tvl_history(timestamp_utc)
    if tvl is not None:
        result["total_lending_tvl"] = tvl
    if tvl_change is not None:
        result["tvl_change_24h_pct"] = tvl_change

    logger.info(f"Fetched {len(result)} historical fields for {timestamp_utc[:10]}")
    return result
