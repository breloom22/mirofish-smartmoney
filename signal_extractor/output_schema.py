"""
Output Schema
Pydantic models for the final simulation signal output (Design Doc Section 6.2).
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ActionType(str, Enum):
    """Possible forced actions an agent type can take."""
    FORCED_DELEVERAGE = "forced_deleverage"
    GAMMA_HEDGE_SELL = "gamma_hedge_sell"
    GAMMA_HEDGE_BUY = "gamma_hedge_buy"
    OUTFLOW_SELLING = "outflow_selling"
    INFLOW_BUYING = "inflow_buying"
    LIQUIDATION_PENDING = "liquidation_pending"
    LIQUIDATION_ACTIVE = "liquidation_active"
    MAX_PAIN_HEDGE = "max_pain_hedge"
    POSITION_HOLD = "position_hold"
    NEUTRAL = "neutral"


class Magnitude(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


class CascadePath(str, Enum):
    LEVERAGE_LIQUIDATION = "leverage_liquidation"
    OPTION_EXPIRY = "option_expiry"
    ETF_FLOW_DRIVEN = "etf_flow_driven"
    MIXED = "mixed"
    NONE = "none"


class AgentAction(BaseModel):
    """Summary of a single agent type's forced action."""
    action: ActionType
    magnitude: Magnitude
    detail: str = ""


class AgentActions(BaseModel):
    """Forced actions by agent type."""
    hedge_fund: AgentAction
    market_maker: AgentAction
    etf: AgentAction
    onchain: AgentAction


class SimulationMetadata(BaseModel):
    """Metadata about the multi-run simulation."""
    num_runs: int
    consensus_rate: float = Field(ge=0.0, le=1.0, description="Fraction of runs agreeing on direction")
    seed_document_hash: str = ""
    avg_run_time_sec: float = 0.0
    total_posts: int = 0


class SingleRunResult(BaseModel):
    """Parsed result from a single simulation run."""
    run_id: str
    direction_score: float = Field(ge=-1.0, le=1.0)
    cascade_detected: bool = False
    cascade_path: CascadePath = CascadePath.NONE
    agent_actions: AgentActions
    post_count: int = 0
    agent_count: int = 0


class SimulationSignal(BaseModel):
    """Final aggregated signal output — the main product of the pipeline."""
    timestamp: datetime
    symbol: str = "BTCUSDT"
    direction_score: float = Field(ge=-1.0, le=1.0)
    cascade_probability: float = Field(ge=0.0, le=1.0)
    risk_level: int = Field(ge=1, le=5)
    dominant_cascade_path: CascadePath
    agent_actions: AgentActions
    simulation_metadata: SimulationMetadata
    run_results: list[SingleRunResult] = []
