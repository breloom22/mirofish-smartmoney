"""
Seed Document Templates
Three sections for MiroFish GraphRAG consumption:
  1. Market Status Report
  2. Market Structure Map
  3. Simulation Question
"""

SECTION_1_MARKET_STATUS = """\
# BTC Market Status Report
**Timestamp:** {{ timestamp }}

## Derivatives Market
- BTC Perpetual Funding Rate: {{ funding_rate_display }} (Regime: {{ regimes.funding }})
- Open Interest: {{ oi_display }} BTC{% if oi_change_4h_pct %} (4h change: {{ oi_change_4h_pct }}%){% endif %}
- Long/Short Account Ratio: {{ long_ratio_display }}
- Forced Liquidations (1h): ${{ liq_display }}
{% if cme_basis_pct %}- CME Futures Basis: {{ cme_basis_pct }}%{% endif %}

## Options Market
- Nearest Expiry: {{ nearest_expiry | default("N/A") }}
- Max Pain: ${{ max_pain_display }}
- Put/Call Ratio: {{ pcr_display }}
- ATM Implied Volatility: {{ iv_atm_display }}% (Regime: {{ regimes.iv }})
- Gamma Concentration Zone: ${{ gamma_low_display }} - ${{ gamma_high_display }}
- Orderbook: Bid Wall ${{ bid_wall_display }}, Ask Wall ${{ ask_wall_display }}

## ETF Flows
- Daily Net Flow: ${{ flow_display }}M ({{ flow_direction }})
- Flow Streak: {{ flow_streak_days }} consecutive days of {{ flow_direction }}
{% if gbtc_premium_pct %}- GBTC Premium/Discount: {{ gbtc_premium_pct }}%{% endif %}
{% if is_quarter_end %}- WARNING: Quarter-end rebalancing period active{% endif %}

## On-chain / DeFi
- Total Lending TVL: ${{ tvl_display }}B{% if tvl_change_24h_pct %} (24h: {{ tvl_change_24h_pct }}%){% endif %}
{% if nearest_major_liq_price %}- Nearest Major Liquidation Cluster: ${{ nearest_major_liq_price }} (${{ nearest_major_liq_volume }}M at risk){% endif %}
{% if stablecoin_depeg %}- ALERT: Stablecoin depeg detected - {{ depeg_details }}{% endif %}
"""

SECTION_2_STRUCTURE_MAP = """\
# Market Structure and Agent Relationships

## Structural Constraints Active

### Hedge Funds (Leveraged Players)
Hedge funds with leveraged BTC positions are subject to forced liquidation when drawdown limits are breached. \
Current funding regime is "{{ regimes.funding }}" \
{% if regimes.funding == "overheated" %}\
indicating excessive long leverage — short hedge obligations are triggered, and funds approaching drawdown limits face forced position reduction.\
{% elif regimes.funding == "overcooled" %}\
indicating shorts are dominant — potential for short squeeze if price reverses upward.\
{% else %}\
indicating balanced leverage conditions — no immediate forced actions but monitoring continues.\
{% endif %}

{% if regimes.oi == "rapid_unwind" %}\
CRITICAL: Open Interest is declining rapidly, suggesting active deleveraging or forced liquidation cascade in progress. \
Additional margin calls may trigger further selling pressure.\
{% elif regimes.oi == "rapid_buildup" %}\
Open Interest is building rapidly, suggesting new leveraged positions are being established. \
This increases systemic risk of cascade liquidation if price moves against the majority.\
{% endif %}

### Market Makers (Delta Hedgers)
Options market makers must maintain delta-neutral positions. \
With ATM IV at {{ iv_atm_display }}% ({{ regimes.iv }}) and nearest expiry {{ nearest_expiry | default("N/A") }}, \
{% if regimes.gamma == "negative" %}\
market makers are NET SHORT GAMMA — they MUST buy as price rises and sell as price falls, AMPLIFYING price moves.\
{% elif regimes.gamma == "positive" %}\
market makers are net long gamma — they sell into rallies and buy dips, DAMPENING price moves.\
{% else %}\
market makers have mixed gamma exposure.\
{% endif %}
\
Max Pain at ${{ max_pain_display }} creates gravitational pull toward that price as expiry approaches.
{% if nearest_expiry %}\
With expiry imminent, gamma effects intensify — expect increased hedging activity in the ${{ gamma_low_display }}-${{ gamma_high_display }} zone.\
{% endif %}

### Passive ETF Flows
Institutional ETF flows are {{ flow_direction }} (${{ flow_display }}M). \
{% if regimes.flow == "heavy_inflow" %}\
Sustained heavy inflows force ETF providers to buy spot BTC regardless of price, creating persistent bid pressure.\
{% elif regimes.flow == "heavy_outflow" %}\
Sustained heavy outflows force ETF providers to sell spot BTC to meet redemptions — this is mechanical selling pressure.\
{% else %}\
Mixed flow pattern — no dominant directional pressure from passive vehicles.\
{% endif %}
{% if is_quarter_end %}\
Quarter-end rebalancing is active — expect portfolio dressing trades and potential forced position adjustments.\
{% endif %}

### On-chain Protocols (Automated Liquidations)
DeFi lending protocols enforce liquidation at hard-coded price thresholds. \
Total lending TVL is ${{ tvl_display }}B. \
{% if nearest_major_liq_price %}\
Major liquidation cluster identified at ${{ nearest_major_liq_price }} with ${{ nearest_major_liq_volume }}M at risk. \
If BTC price approaches this level, on-chain liquidations will cascade automatically.\
{% endif %}
{% if stablecoin_depeg %}\
ALERT: Stablecoin depeg ({{ depeg_details }}) may trigger additional collateral liquidations and credit risk repricing.\
{% endif %}

## Cascade Interaction Map
1. If hedge funds hit drawdown limits → forced selling → price drop
2. Price drop triggers on-chain liquidations → additional selling
3. Market makers with negative gamma MUST sell into the decline (amplification)
4. ETF outflows add mechanical selling pressure
5. Cycle repeats until leverage is flushed or support is found
"""

SECTION_3_QUESTION = """\
# Simulation Question

Given the current market data above, simulate the behavior of institutional agents \
(hedge funds, market makers, ETF providers, and on-chain protocols) over the next 24-48 hours.

For each agent type, determine:
1. What FORCED ACTIONS are they obligated to take under current conditions?
2. What is the probability of a cascade liquidation event?
3. What is the most likely directional impact on BTC price?
4. Which agent type is most likely to trigger the next cascade?

Focus on STRUCTURAL CONSTRAINTS (margin calls, delta hedging obligations, rebalancing rules, \
liquidation thresholds) rather than discretionary trading decisions. \
The goal is to identify predictable forced behaviors, not opinions.
"""
