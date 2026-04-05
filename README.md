# MiroFish Smart Money

**BTC Institutional Behavior Simulation + Cascade Risk Prediction Engine**

A fork of [MiroFish](https://github.com/666ghj/MiroFish) open-source multi-agent engine, customized to simulate **structurally forced behaviors** of large crypto institutions in BTC/ETH futures markets and detect cascade liquidation risks in advance.

---

## Core Thesis

> Large institutions are predictable *because* of their size.

Institutions like JPM and DE Shaw have limited freedom of movement due to AUM scale, risk limits, and regulatory constraints. By modeling this **structural rigidity** with 23 AI agents, we can reverse-engineer *when*, *under what conditions*, and *in which direction* they are forced to move.

---

## Architecture

```
[Data Collection]  ->  [Seed Document]  ->  [Multi-Agent Simulation]  ->  [Signal Extraction]  ->  [Alerts]
 Binance               MarketSnapshot      23 Agents                    Direction Score        Telegram
 Deribit               -> Text Conversion   OASIS Engine (5 rounds)     Cascade Probability    Risk Alert
 DeFiLlama             Regime Classifier    GraphRAG + Graphiti         Risk Level 1~5
 CoinGecko                                  N-run Consensus
```

---

## Agents (23 total)

| Type | Count | Role | Key Forced Rules |
|------|-------|------|-----------------|
| **Hedge Fund** | 10 | Leveraged institution sim | Forced 50% liquidation at -5/-8/-12% drawdown, leverage cap 2x/3x/5x |
| **Market Maker** | 5 | Options delta hedger | Delta-neutral within +/-$5M, gamma sign dictates trend amplification/dampening |
| **Passive ETF** | 3 | IBIT/FBTC/GBTC operators | Mechanical spot buy/sell matching net inflow/outflow, no discretion |
| **On-chain Protocol** | 5 | Aave/Compound/Maker liquidation engines | Instant liquidation at Health Factor < 1.0, protocol-specific penalties |

---

## Signal Output

```json
{
  "direction_score": -0.32,
  "cascade_probability": 0.72,
  "risk_level": 4,
  "dominant_cascade_path": "leverage_liquidation",
  "agent_actions": {
    "hedge_fund":   { "action": "forced_deleverage", "magnitude": "medium" },
    "market_maker": { "action": "neutral",           "magnitude": "none" },
    "etf":          { "action": "inflow_buying",     "magnitude": "high" },
    "onchain":      { "action": "liquidation_active", "magnitude": "medium" }
  }
}
```

---

## Cascade Paths

### 1. Leverage Liquidation Cascade (Downside Acceleration)
```
Price drop -> Hedge fund drawdown limit -> 50% forced liquidation -> Market sell
  -> Further price drop -> On-chain HF < 1.0 -> Collateral liquidation sell
    -> Further price drop -> Market maker negative gamma -> Trend-following hedge sell -> Acceleration
```

### 2. Options Expiry Convergence
```
48h before expiry -> Max Pain convergence -> Post-expiry gamma release -> Volatility explosion
```

### 3. ETF Outflow Cascade
```
Large ETF outflow -> Spot sell -> Futures basis compression -> Carry trade unwind triggered
```

---

## Project Structure

```
mirofish-smartmoney/
├── data_collector/          # 4-source data collection (Binance, Deribit, DeFiLlama, CoinGecko)
│   ├── hedge_fund_data.py   #   Funding rate, OI, forced liquidations, L/S ratio, CME basis
│   ├── market_maker_data.py #   Options OI, Max Pain, PCR, gamma concentration, ATM IV
│   ├── etf_data.py          #   ETF net flow, GBTC premium
│   ├── onchain_data.py      #   Liquidation levels, TVL, stablecoin depeg
│   ├── aggregator.py        #   MarketSnapshot unified dataclass
│   └── storage.py           #   SQLite storage (7-day retention)
├── seed_generator/          # Numeric -> text seed document conversion
│   ├── templates.py         #   Jinja2 templates (market status / structural relations / questions)
│   ├── regime_classifier.py #   Funding/IV/flow/OI/gamma/leverage regime classification
│   ├── generator.py         #   MarketSnapshot -> seed document generation
│   └── validator.py         #   Required entity validation, N/A flooding detection
├── agent_presets/           # 23 agent presets
│   ├── presets.py           #   Agent definitions with ABSOLUTE RULES injected
│   └── preset_loader.py    #   OASIS CSV/JSON conversion
├── signal_extractor/        # Simulation output -> trading signals
│   ├── report_parser.py     #   LLM parsing (Method A) + keyword fallback (Method B)
│   ├── direction_scorer.py  #   Weighted-average direction score by agent type
│   ├── cascade_estimator.py #   Cross-reference based cascade probability
│   ├── risk_classifier.py   #   5-level risk matrix
│   └── multi_run.py         #   N-run consensus execution
├── orchestrator/            # Scheduler + pipeline
│   ├── pipeline.py          #   Full pipeline: collect -> seed -> N-sim -> signal -> alert
│   ├── scheduler.py         #   APScheduler (hourly / trigger / expiry proximity)
│   └── trigger_detector.py  #   OI +/-8%, liquidation $50M, stablecoin depeg
├── backtest/                # Historical event backtesting
│   ├── runner.py            #   Backtest execution engine
│   ├── historical_fetcher.py#   Historical data retrieval
│   ├── calibration.py       #   Parameter calibration
│   └── report_generator.py  #   Backtest report generation
├── monitoring/              # Alerts + health check
│   ├── alerts.py            #   Telegram bot alerts
│   └── health_check.py      #   Signal/data freshness, Neo4j status
├── config/settings.yaml     # Global configuration
├── deploy/                  # Deployment
│   ├── docker-compose.graphiti.yml   # Neo4j + Graphiti containers
│   ├── mirofish-smartmoney.service   # systemd service
│   └── setup.sh                      # Deployment script
├── backend/                 # MiroFish original fork (with Graphiti adapter)
├── frontend/                # Vue.js web dashboard
├── graphiti-server/         # Graphiti (Zep) - knowledge graph memory
├── tests/                   # Test suite
└── run_smartmoney_simulation.py  # Standalone simulation runner
```

---

## Tech Stack

| Component | Technology |
|-----------|-----------|
| Simulation Engine | MiroFish (OASIS-based multi-agent) |
| Agent Memory | Graphiti self-hosted + Neo4j (replaces Zep Cloud) |
| App LLM | DeepSeek `deepseek-chat` |
| Graphiti Internal LLM | OpenAI `gpt-4o-mini` (Structured Output required) |
| Embedding | OpenAI `text-embedding-3-small` |
| Scheduler | APScheduler (1h regular / 5min trigger check / 15min expiry proximity) |
| Alerts | Telegram Bot API |
| Data Storage | SQLite (7-day snapshot retention) |
| Deployment | Docker Compose + Windows Task Scheduler |

---

## Quick Start

### Prerequisites

- Python >= 3.11, <= 3.12
- Node.js 18+
- Docker & Docker Compose (for Graphiti/Neo4j)
- API Keys: OpenAI (embedding required), DeepSeek (app LLM)

### 1. Environment Setup

```bash
cd mirofish-smartmoney
cp backend/.env.example backend/.env  # or create manually
```

Edit `backend/.env`:
```env
# App LLM (DeepSeek)
LLM_API_KEY=sk-deepseek-xxxxx
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL_NAME=deepseek-chat

# Embedding + Graphiti Internal (OpenAI)
OPENAI_API_KEY=sk-xxxxx

# Alerts (optional)
TELEGRAM_BOT_TOKEN=your_token
TELEGRAM_CHAT_ID=your_chat_id
```

### 2. Clone Graphiti Server

```bash
git clone https://github.com/getzep/graphiti.git graphiti-server
```

### 3. Start Graphiti + Neo4j

```bash
docker compose -f deploy/docker-compose.graphiti.yml up -d
```

### 4. Install Dependencies & Run

```bash
npm run setup:all
npm run dev
```

### 5. Run Simulation Directly

```bash
python run_smartmoney_simulation.py
```

Signal output is written to `signals/latest.json`.

---

## Scheduler

The orchestrator runs 3 parallel schedules:

| Schedule | Interval | Trigger Condition |
|----------|----------|-------------------|
| Regular | 1 hour | Every hour on the hour |
| Event Trigger | 5 min check | OI +/-8%, liquidation $50M, stablecoin depeg |
| Expiry Proximity | 15 min | Activates 48h before options expiry |

```bash
python -m orchestrator.scheduler
```

---

## LLM Cost

| Purpose | Model | Note |
|---------|-------|------|
| OASIS Simulation | DeepSeek `deepseek-chat` | Highest token consumption |
| Signal Parsing | DeepSeek `deepseek-chat` | 4 calls per run |
| Graphiti Entity Extraction | OpenAI `gpt-4o-mini` | Structured Output required |
| Embedding | OpenAI `text-embedding-3-small` | Very low cost |

**Pipeline per run:** ~$0.15 (5 simulation runs x 5 rounds x 23 agents)

**Estimated monthly cost:** $35~120 depending on execution frequency.

---

## Current Status

- **Phase 0~5**: Complete (~4,100 lines custom Python)
- **Phase 6** (Paper trading + calibration): In progress
- Agent rule compliance: 90%+
- Cascade patterns emerging spontaneously in simulations

### Calibration Needed
1. **Cascade Probability correction** - currently 1.0 in all runs due to LLM herd bias; `cascade_factor: 0.417` applied as interim fix
2. **Direction Score threshold validation** against real price movements
3. **Agent type weight optimization**

---

## Data Sources

| Source | Status | Note |
|--------|--------|------|
| Binance Funding/OI/L-S | OK | `allForceOrders` returns 400 (VPN required) |
| Deribit Options | OK | Max Pain, PCR, IV collection |
| DeFiLlama TVL | OK | Liquidations endpoint intermittent 500 |
| CoinGecko Stablecoins | OK | Within 10K monthly call limit |

---

## License

AGPL-3.0 - Following the original MiroFish license.

## Acknowledgments

- [MiroFish](https://github.com/666ghj/MiroFish) - Base multi-agent simulation engine
- [Graphiti](https://github.com/getzep/graphiti) - Knowledge graph memory for agents
- [OASIS](https://github.com/camel-ai/oasis) - Social simulation framework
