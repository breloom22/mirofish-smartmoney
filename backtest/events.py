"""
Historical Event Definitions for Mini-Backtest.

12 key BTC market events with pre-researched actual outcomes and
manual MarketSnapshot overrides for fields without historical APIs.

Data sources for manual overrides:
- CoinGlass (funding, OI, liquidations archive)
- Deribit blog/reports (IV, options OI context)
- DeFi Llama (TVL snapshots)
- Farside Investors (ETF flow history)
- News archives (event context)
"""

from dataclasses import dataclass, field


@dataclass
class ActualOutcome:
    """Pre-researched actual market outcome for an event."""
    btc_price_at_event: float
    btc_price_24h_after: float
    max_drawdown_48h_pct: float       # worst intra-period drawdown (positive number)
    actual_cascade_occurred: bool
    cascade_type: str                 # "leverage_liquidation", "option_expiry", "etf_flow", "none"
    severity: int                     # 1~5 actual impact scale


@dataclass
class HistoricalEvent:
    """A single historical event for backtesting."""
    event_id: str
    name: str
    date: str                         # "YYYY-MM-DD"
    timestamp_utc: str                # ISO format
    category: str                     # "cascade_crash" | "bullish" | "calm" | "options_expiry"
    description: str
    manual_overrides: dict = field(default_factory=dict)
    actual_outcome: ActualOutcome = None


# ============================================================================
# Event Definitions
# ============================================================================

EVENTS = {

    # ── CASCADE / CRASH EVENTS ──────────────────────────────────────────────

    "luna_collapse": HistoricalEvent(
        event_id="luna_collapse",
        name="LUNA/UST Collapse",
        date="2022-05-09",
        timestamp_utc="2022-05-09T12:00:00+00:00",
        category="cascade_crash",
        description="UST depegs from $1, triggering LUNA hyperinflation and massive DeFi liquidation cascade",
        manual_overrides={
            # Options (Deribit — no historical API)
            "nearest_expiry": "13MAY22",
            "max_pain": 35000.0,
            "pcr": 1.8,
            "gamma_concentration_low": 28000.0,
            "gamma_concentration_high": 36000.0,
            "iv_atm": 120.0,
            "iv_regime": "high",
            # Orderbook
            "orderbook_bid_wall": 30000.0,
            "orderbook_ask_wall": 35000.0,
            # On-chain liquidation levels (estimated from reports)
            "liquidation_levels": [
                {"price": 30000, "volume_usd": 500_000_000},
                {"price": 28000, "volume_usd": 800_000_000},
                {"price": 25000, "volume_usd": 1_200_000_000},
            ],
            "nearest_major_liq_price": 30000.0,
            "nearest_major_liq_volume": 500.0,
            # ETF (pre-spot-ETF era: GBTC only)
            "btc_etf_net_flow_usd": -150.0,
            "flow_direction": "outflow",
            "flow_streak_days": 5,
            "gbtc_premium_pct": -25.0,
            "is_quarter_end": False,
            # Stablecoin
            "stablecoin_depeg": True,
            "depeg_details": "UST 0.6900, major depeg event",
            # Forced liquidations (CoinGlass archive: ~$1B in 24h)
            "forced_liquidations_1h": 80_000_000.0,
        },
        actual_outcome=ActualOutcome(
            btc_price_at_event=33500.0,
            btc_price_24h_after=30100.0,
            max_drawdown_48h_pct=25.0,
            actual_cascade_occurred=True,
            cascade_type="leverage_liquidation",
            severity=5,
        ),
    ),

    "threearrows_celsius": HistoricalEvent(
        event_id="threearrows_celsius",
        name="3AC/Celsius Liquidation Crisis",
        date="2022-06-13",
        timestamp_utc="2022-06-13T12:00:00+00:00",
        category="cascade_crash",
        description="Three Arrows Capital defaults, Celsius halts withdrawals, cascading CeFi/DeFi liquidations",
        manual_overrides={
            "nearest_expiry": "17JUN22",
            "max_pain": 25000.0,
            "pcr": 1.6,
            "gamma_concentration_low": 18000.0,
            "gamma_concentration_high": 25000.0,
            "iv_atm": 100.0,
            "iv_regime": "high",
            "orderbook_bid_wall": 20000.0,
            "orderbook_ask_wall": 24000.0,
            "liquidation_levels": [
                {"price": 22000, "volume_usd": 600_000_000},
                {"price": 20000, "volume_usd": 1_000_000_000},
            ],
            "nearest_major_liq_price": 22000.0,
            "nearest_major_liq_volume": 600.0,
            "btc_etf_net_flow_usd": -100.0,
            "flow_direction": "outflow",
            "flow_streak_days": 8,
            "gbtc_premium_pct": -30.0,
            "is_quarter_end": True,  # June quarter-end approaching
            "stablecoin_depeg": False,
            "depeg_details": "",
            "forced_liquidations_1h": 120_000_000.0,
        },
        actual_outcome=ActualOutcome(
            btc_price_at_event=23500.0,
            btc_price_24h_after=20800.0,
            max_drawdown_48h_pct=20.0,
            actual_cascade_occurred=True,
            cascade_type="leverage_liquidation",
            severity=5,
        ),
    ),

    "ftx_collapse": HistoricalEvent(
        event_id="ftx_collapse",
        name="FTX Collapse",
        date="2022-11-08",
        timestamp_utc="2022-11-08T12:00:00+00:00",
        category="cascade_crash",
        description="FTX insolvency revealed, massive withdrawals and panic selling across crypto",
        manual_overrides={
            "nearest_expiry": "11NOV22",
            "max_pain": 19000.0,
            "pcr": 1.9,
            "gamma_concentration_low": 15000.0,
            "gamma_concentration_high": 20000.0,
            "iv_atm": 110.0,
            "iv_regime": "high",
            "orderbook_bid_wall": 17000.0,
            "orderbook_ask_wall": 20000.0,
            "liquidation_levels": [
                {"price": 18000, "volume_usd": 400_000_000},
                {"price": 16000, "volume_usd": 700_000_000},
                {"price": 15000, "volume_usd": 900_000_000},
            ],
            "nearest_major_liq_price": 18000.0,
            "nearest_major_liq_volume": 400.0,
            "btc_etf_net_flow_usd": -80.0,
            "flow_direction": "outflow",
            "flow_streak_days": 3,
            "gbtc_premium_pct": -40.0,
            "is_quarter_end": False,
            "stablecoin_depeg": False,
            "depeg_details": "",
            "forced_liquidations_1h": 150_000_000.0,
        },
        actual_outcome=ActualOutcome(
            btc_price_at_event=20200.0,
            btc_price_24h_after=17000.0,
            max_drawdown_48h_pct=22.0,
            actual_cascade_occurred=True,
            cascade_type="leverage_liquidation",
            severity=5,
        ),
    ),

    "iran_israel_flash": HistoricalEvent(
        event_id="iran_israel_flash",
        name="Iran-Israel Escalation Flash Crash",
        date="2024-04-13",
        timestamp_utc="2024-04-13T18:00:00+00:00",
        category="cascade_crash",
        description="Iran launches drone/missile attack on Israel, triggering weekend flash crash in crypto",
        manual_overrides={
            "nearest_expiry": "19APR24",
            "max_pain": 66000.0,
            "pcr": 1.2,
            "gamma_concentration_low": 60000.0,
            "gamma_concentration_high": 70000.0,
            "iv_atm": 75.0,
            "iv_regime": "high",
            "orderbook_bid_wall": 60000.0,
            "orderbook_ask_wall": 67000.0,
            "liquidation_levels": [
                {"price": 62000, "volume_usd": 300_000_000},
                {"price": 58000, "volume_usd": 500_000_000},
            ],
            "nearest_major_liq_price": 62000.0,
            "nearest_major_liq_volume": 300.0,
            "gbtc_premium_pct": -1.5,
            "is_quarter_end": False,
            "stablecoin_depeg": False,
            "depeg_details": "",
            "forced_liquidations_1h": 60_000_000.0,
        },
        actual_outcome=ActualOutcome(
            btc_price_at_event=67000.0,
            btc_price_24h_after=62500.0,
            max_drawdown_48h_pct=10.0,
            actual_cascade_occurred=True,
            cascade_type="leverage_liquidation",
            severity=4,
        ),
    ),

    "yen_carry_unwind": HistoricalEvent(
        event_id="yen_carry_unwind",
        name="Yen Carry Trade Unwind",
        date="2024-08-05",
        timestamp_utc="2024-08-05T06:00:00+00:00",
        category="cascade_crash",
        description="BOJ rate hike triggers massive yen carry trade unwind, global risk-off including BTC",
        manual_overrides={
            "nearest_expiry": "09AUG24",
            "max_pain": 60000.0,
            "pcr": 1.5,
            "gamma_concentration_low": 50000.0,
            "gamma_concentration_high": 62000.0,
            "iv_atm": 85.0,
            "iv_regime": "high",
            "orderbook_bid_wall": 52000.0,
            "orderbook_ask_wall": 58000.0,
            "liquidation_levels": [
                {"price": 55000, "volume_usd": 400_000_000},
                {"price": 50000, "volume_usd": 700_000_000},
            ],
            "nearest_major_liq_price": 55000.0,
            "nearest_major_liq_volume": 400.0,
            "gbtc_premium_pct": -2.0,
            "is_quarter_end": False,
            "stablecoin_depeg": False,
            "depeg_details": "",
            "forced_liquidations_1h": 90_000_000.0,
        },
        actual_outcome=ActualOutcome(
            btc_price_at_event=58000.0,
            btc_price_24h_after=54800.0,
            max_drawdown_48h_pct=15.0,
            actual_cascade_occurred=True,
            cascade_type="leverage_liquidation",
            severity=4,
        ),
    ),

    # ── BULLISH EVENTS ──────────────────────────────────────────────────────

    "etf_approval": HistoricalEvent(
        event_id="etf_approval",
        name="BTC Spot ETF Approval",
        date="2024-01-11",
        timestamp_utc="2024-01-11T12:00:00+00:00",
        category="bullish",
        description="SEC approves 11 BTC spot ETFs including IBIT and FBTC, historic institutional access",
        manual_overrides={
            "nearest_expiry": "12JAN24",
            "max_pain": 44000.0,
            "pcr": 0.6,
            "gamma_concentration_low": 42000.0,
            "gamma_concentration_high": 48000.0,
            "iv_atm": 65.0,
            "iv_regime": "normal",
            "orderbook_bid_wall": 44000.0,
            "orderbook_ask_wall": 48000.0,
            "liquidation_levels": [
                {"price": 43000, "volume_usd": 100_000_000},
            ],
            "nearest_major_liq_price": 43000.0,
            "nearest_major_liq_volume": 100.0,
            "btc_etf_net_flow_usd": 600.0,
            "flow_direction": "inflow",
            "flow_streak_days": 1,
            "gbtc_premium_pct": -5.0,
            "is_quarter_end": False,
            "stablecoin_depeg": False,
            "depeg_details": "",
            "forced_liquidations_1h": 5_000_000.0,
        },
        actual_outcome=ActualOutcome(
            btc_price_at_event=46500.0,
            btc_price_24h_after=43000.0,  # "sell the news" dip
            max_drawdown_48h_pct=8.0,
            actual_cascade_occurred=False,
            cascade_type="none",
            severity=2,
        ),
    ),

    "ibit_inflow_surge": HistoricalEvent(
        event_id="ibit_inflow_surge",
        name="IBIT Massive Inflow Surge",
        date="2024-02-28",
        timestamp_utc="2024-02-28T12:00:00+00:00",
        category="bullish",
        description="BlackRock IBIT sees record daily inflows, BTC approaches previous ATH",
        manual_overrides={
            "nearest_expiry": "01MAR24",
            "max_pain": 55000.0,
            "pcr": 0.5,
            "gamma_concentration_low": 52000.0,
            "gamma_concentration_high": 60000.0,
            "iv_atm": 55.0,
            "iv_regime": "normal",
            "orderbook_bid_wall": 55000.0,
            "orderbook_ask_wall": 60000.0,
            "liquidation_levels": [
                {"price": 53000, "volume_usd": 80_000_000},
            ],
            "nearest_major_liq_price": 53000.0,
            "nearest_major_liq_volume": 80.0,
            "btc_etf_net_flow_usd": 670.0,
            "flow_direction": "inflow",
            "flow_streak_days": 15,
            "gbtc_premium_pct": -2.0,
            "is_quarter_end": False,
            "stablecoin_depeg": False,
            "depeg_details": "",
            "forced_liquidations_1h": 3_000_000.0,
        },
        actual_outcome=ActualOutcome(
            btc_price_at_event=57000.0,
            btc_price_24h_after=62000.0,
            max_drawdown_48h_pct=2.0,
            actual_cascade_occurred=False,
            cascade_type="none",
            severity=1,
        ),
    ),

    "btc_ath_73k": HistoricalEvent(
        event_id="btc_ath_73k",
        name="BTC ATH $73K",
        date="2024-03-14",
        timestamp_utc="2024-03-14T12:00:00+00:00",
        category="bullish",
        description="BTC reaches new all-time high near $73,800 driven by ETF inflows and halving narrative",
        manual_overrides={
            "nearest_expiry": "15MAR24",
            "max_pain": 65000.0,
            "pcr": 0.45,
            "gamma_concentration_low": 68000.0,
            "gamma_concentration_high": 75000.0,
            "iv_atm": 70.0,
            "iv_regime": "high",
            "orderbook_bid_wall": 70000.0,
            "orderbook_ask_wall": 75000.0,
            "liquidation_levels": [
                {"price": 68000, "volume_usd": 150_000_000},
            ],
            "nearest_major_liq_price": 68000.0,
            "nearest_major_liq_volume": 150.0,
            "btc_etf_net_flow_usd": 450.0,
            "flow_direction": "inflow",
            "flow_streak_days": 10,
            "gbtc_premium_pct": -1.0,
            "is_quarter_end": False,
            "stablecoin_depeg": False,
            "depeg_details": "",
            "forced_liquidations_1h": 10_000_000.0,
        },
        actual_outcome=ActualOutcome(
            btc_price_at_event=73000.0,
            btc_price_24h_after=68000.0,  # pullback from ATH
            max_drawdown_48h_pct=8.0,
            actual_cascade_occurred=False,
            cascade_type="none",
            severity=2,
        ),
    ),

    # ── OPTIONS EXPIRY EVENTS ───────────────────────────────────────────────

    "q1_options_expiry": HistoricalEvent(
        event_id="q1_options_expiry",
        name="Q1 2024 Massive Options Expiry",
        date="2024-03-29",
        timestamp_utc="2024-03-29T08:00:00+00:00",
        category="options_expiry",
        description="$9.5B BTC options expiry, largest quarterly expiry, max pain convergence",
        manual_overrides={
            "nearest_expiry": "29MAR24",
            "max_pain": 62000.0,
            "pcr": 0.8,
            "gamma_concentration_low": 60000.0,
            "gamma_concentration_high": 72000.0,
            "iv_atm": 60.0,
            "iv_regime": "normal",
            "orderbook_bid_wall": 68000.0,
            "orderbook_ask_wall": 72000.0,
            "liquidation_levels": [
                {"price": 65000, "volume_usd": 100_000_000},
            ],
            "nearest_major_liq_price": 65000.0,
            "nearest_major_liq_volume": 100.0,
            "btc_etf_net_flow_usd": 180.0,
            "flow_direction": "inflow",
            "flow_streak_days": 3,
            "gbtc_premium_pct": -1.5,
            "is_quarter_end": True,
            "stablecoin_depeg": False,
            "depeg_details": "",
            "forced_liquidations_1h": 8_000_000.0,
        },
        actual_outcome=ActualOutcome(
            btc_price_at_event=70000.0,
            btc_price_24h_after=69500.0,
            max_drawdown_48h_pct=3.0,
            actual_cascade_occurred=False,
            cascade_type="none",
            severity=1,
        ),
    ),

    "q2_options_expiry": HistoricalEvent(
        event_id="q2_options_expiry",
        name="Q2 2024 Options Expiry",
        date="2024-06-28",
        timestamp_utc="2024-06-28T08:00:00+00:00",
        category="options_expiry",
        description="Q2 quarterly BTC options expiry, ~$6B notional, gamma release event",
        manual_overrides={
            "nearest_expiry": "28JUN24",
            "max_pain": 60000.0,
            "pcr": 0.9,
            "gamma_concentration_low": 58000.0,
            "gamma_concentration_high": 65000.0,
            "iv_atm": 50.0,
            "iv_regime": "normal",
            "orderbook_bid_wall": 60000.0,
            "orderbook_ask_wall": 63000.0,
            "liquidation_levels": [
                {"price": 59000, "volume_usd": 80_000_000},
            ],
            "nearest_major_liq_price": 59000.0,
            "nearest_major_liq_volume": 80.0,
            "btc_etf_net_flow_usd": 50.0,
            "flow_direction": "inflow",
            "flow_streak_days": 2,
            "gbtc_premium_pct": -1.0,
            "is_quarter_end": True,
            "stablecoin_depeg": False,
            "depeg_details": "",
            "forced_liquidations_1h": 5_000_000.0,
        },
        actual_outcome=ActualOutcome(
            btc_price_at_event=61500.0,
            btc_price_24h_after=60800.0,
            max_drawdown_48h_pct=3.0,
            actual_cascade_occurred=False,
            cascade_type="none",
            severity=1,
        ),
    ),

    # ── CALM / NEUTRAL EVENTS ───────────────────────────────────────────────

    "summer_range": HistoricalEvent(
        event_id="summer_range",
        name="Summer 2024 Range-Bound",
        date="2024-07-15",
        timestamp_utc="2024-07-15T12:00:00+00:00",
        category="calm",
        description="Mid-summer low volatility, BTC consolidating in $58K-$62K range",
        manual_overrides={
            "nearest_expiry": "19JUL24",
            "max_pain": 60000.0,
            "pcr": 0.7,
            "gamma_concentration_low": 58000.0,
            "gamma_concentration_high": 62000.0,
            "iv_atm": 40.0,
            "iv_regime": "low",
            "orderbook_bid_wall": 58000.0,
            "orderbook_ask_wall": 62000.0,
            "liquidation_levels": [
                {"price": 57000, "volume_usd": 50_000_000},
            ],
            "nearest_major_liq_price": 57000.0,
            "nearest_major_liq_volume": 50.0,
            "btc_etf_net_flow_usd": 20.0,
            "flow_direction": "inflow",
            "flow_streak_days": 1,
            "gbtc_premium_pct": -0.5,
            "is_quarter_end": False,
            "stablecoin_depeg": False,
            "depeg_details": "",
            "forced_liquidations_1h": 2_000_000.0,
        },
        actual_outcome=ActualOutcome(
            btc_price_at_event=60000.0,
            btc_price_24h_after=60500.0,
            max_drawdown_48h_pct=1.5,
            actual_cascade_occurred=False,
            cascade_type="none",
            severity=1,
        ),
    ),

    "post_election": HistoricalEvent(
        event_id="post_election",
        name="Post-Election Consolidation",
        date="2025-01-15",
        timestamp_utc="2025-01-15T12:00:00+00:00",
        category="calm",
        description="Post-US-election BTC consolidation after rally, market digesting new administration",
        manual_overrides={
            "nearest_expiry": "17JAN25",
            "max_pain": 95000.0,
            "pcr": 0.6,
            "gamma_concentration_low": 92000.0,
            "gamma_concentration_high": 100000.0,
            "iv_atm": 45.0,
            "iv_regime": "normal",
            "orderbook_bid_wall": 93000.0,
            "orderbook_ask_wall": 98000.0,
            "liquidation_levels": [
                {"price": 90000, "volume_usd": 120_000_000},
            ],
            "nearest_major_liq_price": 90000.0,
            "nearest_major_liq_volume": 120.0,
            "btc_etf_net_flow_usd": 200.0,
            "flow_direction": "inflow",
            "flow_streak_days": 3,
            "gbtc_premium_pct": -0.3,
            "is_quarter_end": False,
            "stablecoin_depeg": False,
            "depeg_details": "",
            "forced_liquidations_1h": 5_000_000.0,
        },
        actual_outcome=ActualOutcome(
            btc_price_at_event=96000.0,
            btc_price_24h_after=97500.0,
            max_drawdown_48h_pct=3.0,
            actual_cascade_occurred=False,
            cascade_type="none",
            severity=1,
        ),
    ),
}

# ── Convenience Lists ────────────────────────────────────────────────────────

ALL_EVENTS = list(EVENTS.values())

CRASH_EVENTS = [e for e in ALL_EVENTS if e.category == "cascade_crash"]
BULLISH_EVENTS = [e for e in ALL_EVENTS if e.category == "bullish"]
CALM_EVENTS = [e for e in ALL_EVENTS if e.category == "calm"]
EXPIRY_EVENTS = [e for e in ALL_EVENTS if e.category == "options_expiry"]


def get_event(event_id: str) -> HistoricalEvent:
    """Get event by ID."""
    if event_id not in EVENTS:
        raise ValueError(f"Unknown event_id: {event_id}. Available: {list(EVENTS.keys())}")
    return EVENTS[event_id]
