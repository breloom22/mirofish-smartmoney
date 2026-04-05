"""
Data Collector Configuration
Polling intervals, API endpoints, and thresholds.
"""

# --- Polling intervals (seconds) ---
POLL_HEDGE_FUND = 5 * 60       # 5 min
POLL_MARKET_MAKER = 15 * 60    # 15 min
POLL_ETF_FLOW = 24 * 60 * 60   # daily (after US market close)
POLL_ETF_PREMIUM = 60 * 60     # 1 hour
POLL_ONCHAIN_DEFI = 15 * 60    # 15 min
POLL_ONCHAIN_STABLE = 5 * 60   # 5 min

# --- Binance Futures API ---
BINANCE_FAPI_BASE = "https://fapi.binance.com"
BINANCE_FUNDING_RATE = "/fapi/v1/fundingRate"
BINANCE_OPEN_INTEREST = "/fapi/v1/openInterest"
BINANCE_FORCE_ORDERS = "/fapi/v1/allForceOrders"
BINANCE_LONG_SHORT_RATIO = "/futures/data/globalLongShortAccountRatio"
BINANCE_DEPTH = "/fapi/v1/depth"
BINANCE_SYMBOL = "BTCUSDT"
BINANCE_RATE_LIMIT_PER_MIN = 1200

# --- Deribit API ---
DERIBIT_BASE = "https://www.deribit.com/api/v2"
DERIBIT_BOOK_SUMMARY = "/public/get_book_summary_by_currency"
DERIBIT_TICKER = "/public/ticker"
DERIBIT_CURRENCY = "BTC"

# --- ETF Data ---
SOSOVALUE_URL = "https://sosovalue.com/assets/etf/us-btc-spot"
FARSIDE_URL = "https://farside.co.uk/btc/"
GBTC_TICKER = "GBTC"
BTC_SPOT_TICKER = "BTC-USD"
BTC_FUTURES_TICKER = "BTC=F"

# --- On-chain / DeFi ---
DEFILLAMA_LIQUIDATIONS = "https://api.llama.fi/overview/liquidations/ethereum"
DEFILLAMA_PROTOCOLS = "https://api.llama.fi/protocols"
COINGECKO_STABLECOIN_URL = "https://api.coingecko.com/api/v3/simple/price"
COINGECKO_STABLE_IDS = "tether,usd-coin,dai"
STABLECOIN_DEPEG_THRESHOLD = 0.005  # +/- 0.5%

# --- HTTP Client ---
HTTP_TIMEOUT = 30               # seconds
HTTP_MAX_RETRIES = 3
HTTP_BACKOFF_BASE = 2           # exponential backoff base (seconds)

# --- Storage ---
SQLITE_DB_PATH = "data/market_snapshots.db"
DATA_RETENTION_DAYS = 7

# --- User-Agent ---
USER_AGENT = "MiroFish-SmartMoney/1.0 (data collector)"
