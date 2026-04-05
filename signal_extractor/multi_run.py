"""
Multi-Run Executor
Runs N simulations with the same seed and aggregates Direction/Cascade/Risk signals.

Usage:
    from signal_extractor.multi_run import run_multi, extract_signal_from_db

    # Option 1: Run fresh simulations + extract
    signal = run_multi(n=5, max_rounds=5)

    # Option 2: Extract from existing simulation DBs
    signal = extract_signal_from_dbs(["sim1/twitter_simulation.db", "sim2/..."])
"""

import hashlib
import json
import logging
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone

import yaml

from .cascade_estimator import estimate_cascade_single, estimate_cascade_multi
from .direction_scorer import score_direction
from .output_schema import (
    ActionType, AgentAction, AgentActions, CascadePath,
    Magnitude, SimulationMetadata, SimulationSignal, SingleRunResult,
)
from .report_parser import parse_simulation
from .risk_classifier import classify_risk

logger = logging.getLogger(__name__)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
SETTINGS_PATH = os.path.join(ROOT_DIR, "config", "settings.yaml")


def _load_calibration() -> dict:
    """Load calibration settings from settings.yaml."""
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            settings = yaml.safe_load(f)
        return settings.get("calibration", {})
    except Exception as e:
        logger.warning(f"Failed to load calibration settings: {e}")
        return {}


def _map_action(action_str: str) -> ActionType:
    """Map parsed action string to ActionType enum."""
    mapping = {
        "forced_sell": ActionType.FORCED_DELEVERAGE,
        "sell_bias": ActionType.GAMMA_HEDGE_SELL,
        "neutral": ActionType.NEUTRAL,
        "buy_bias": ActionType.INFLOW_BUYING,
        "forced_buy": ActionType.INFLOW_BUYING,
    }
    return mapping.get(action_str, ActionType.NEUTRAL)


def _map_action_for_type(action_str: str, agent_type: str) -> ActionType:
    """Map parsed action to type-specific ActionType."""
    if action_str == "neutral":
        return ActionType.NEUTRAL

    type_actions = {
        "hedge_fund": {
            "forced_sell": ActionType.FORCED_DELEVERAGE,
            "sell_bias": ActionType.POSITION_HOLD,
            "buy_bias": ActionType.POSITION_HOLD,
            "forced_buy": ActionType.POSITION_HOLD,
        },
        "market_maker": {
            "forced_sell": ActionType.GAMMA_HEDGE_SELL,
            "sell_bias": ActionType.GAMMA_HEDGE_SELL,
            "buy_bias": ActionType.GAMMA_HEDGE_BUY,
            "forced_buy": ActionType.GAMMA_HEDGE_BUY,
        },
        "etf": {
            "forced_sell": ActionType.OUTFLOW_SELLING,
            "sell_bias": ActionType.OUTFLOW_SELLING,
            "buy_bias": ActionType.INFLOW_BUYING,
            "forced_buy": ActionType.INFLOW_BUYING,
        },
        "onchain": {
            "forced_sell": ActionType.LIQUIDATION_ACTIVE,
            "sell_bias": ActionType.LIQUIDATION_PENDING,
            "buy_bias": ActionType.NEUTRAL,
            "forced_buy": ActionType.NEUTRAL,
        },
    }
    return type_actions.get(agent_type, {}).get(action_str, ActionType.NEUTRAL)


def _map_magnitude(mag_str: str) -> Magnitude:
    return Magnitude(mag_str) if mag_str in Magnitude.__members__.values() else Magnitude.NONE


def _map_cascade_path(path_str: str) -> CascadePath:
    mapping = {
        "leverage_liquidation": CascadePath.LEVERAGE_LIQUIDATION,
        "option_expiry": CascadePath.OPTION_EXPIRY,
        "etf_flow_driven": CascadePath.ETF_FLOW_DRIVEN,
        "mixed": CascadePath.MIXED,
        "none": CascadePath.NONE,
    }
    return mapping.get(path_str, CascadePath.NONE)


def extract_signal_from_db(db_path: str, sim_id: str = "", use_llm: bool = True) -> SingleRunResult:
    """
    Extract a SingleRunResult from one simulation DB.

    Args:
        db_path: Path to twitter_simulation.db
        sim_id: Simulation identifier
        use_llm: Use LLM parsing (True) or keyword fallback (False)

    Returns:
        SingleRunResult
    """
    parsed = parse_simulation(db_path, sim_id=sim_id, use_llm=use_llm)

    # Score direction
    direction = score_direction(parsed)

    # Estimate cascade
    cascade_detected, cascade_path = estimate_cascade_single(parsed)

    # Build agent actions
    def _get_action(atype: str) -> AgentAction:
        s = parsed.summaries.get(atype)
        if not s:
            return AgentAction(action=ActionType.NEUTRAL, magnitude=Magnitude.NONE)
        return AgentAction(
            action=_map_action_for_type(s.action, atype),
            magnitude=_map_magnitude(s.magnitude),
            detail=s.detail,
        )

    agent_actions = AgentActions(
        hedge_fund=_get_action("hedge_fund"),
        market_maker=_get_action("market_maker"),
        etf=_get_action("etf"),
        onchain=_get_action("onchain"),
    )

    return SingleRunResult(
        run_id=sim_id or os.path.basename(os.path.dirname(db_path)),
        direction_score=round(direction, 4),
        cascade_detected=cascade_detected,
        cascade_path=_map_cascade_path(cascade_path),
        agent_actions=agent_actions,
        post_count=parsed.total_posts,
        agent_count=parsed.agent_count,
    )


def extract_signal_from_dbs(
    db_paths: list[str],
    seed_doc_hash: str = "",
    use_llm: bool = True,
) -> SimulationSignal:
    """
    Extract aggregated signal from multiple simulation DBs.

    Args:
        db_paths: List of paths to twitter_simulation.db files
        seed_doc_hash: Hash of the seed document used
        use_llm: Use LLM parsing

    Returns:
        SimulationSignal (the final product)
    """
    run_results: list[SingleRunResult] = []
    cascade_results: list[tuple[bool, str]] = []

    for db_path in db_paths:
        sim_id = os.path.basename(os.path.dirname(db_path))
        try:
            result = extract_signal_from_db(db_path, sim_id=sim_id, use_llm=use_llm)
            run_results.append(result)
            cascade_results.append((result.cascade_detected, result.cascade_path.value))
        except Exception as e:
            logger.error(f"Failed to extract from {db_path}: {e}")
            continue

    if not run_results:
        raise ValueError("No valid simulation results to aggregate")

    return _aggregate_results(run_results, cascade_results, seed_doc_hash)


def _aggregate_results(
    run_results: list[SingleRunResult],
    cascade_results: list[tuple[bool, str]],
    seed_doc_hash: str,
) -> SimulationSignal:
    """Aggregate multiple run results into a single signal."""
    n = len(run_results)

    # Average direction score
    avg_direction = sum(r.direction_score for r in run_results) / n

    # Cascade probability from multi-run
    cascade_prob, dominant_path = estimate_cascade_multi(cascade_results)

    # Apply calibration factor from backtest results
    cal = _load_calibration()
    cascade_factor = cal.get("cascade_factor", 1.0)
    if cascade_factor < 1.0:
        cascade_prob = min(1.0, cascade_prob * cascade_factor)
        logger.info(f"Cascade probability after calibration (×{cascade_factor}): {cascade_prob:.3f}")

    # Risk level from aggregated metrics
    risk_level = classify_risk(avg_direction, cascade_prob)

    # Consensus rate: fraction of runs agreeing on direction sign
    if avg_direction >= 0:
        consensus = sum(1 for r in run_results if r.direction_score >= 0) / n
    else:
        consensus = sum(1 for r in run_results if r.direction_score < 0) / n

    # Aggregate agent actions (use most common action per type)
    def _most_common_action(results: list[SingleRunResult], get_fn) -> AgentAction:
        actions = [get_fn(r.agent_actions) for r in results]
        action_counts: dict[str, int] = {}
        for a in actions:
            key = a.action.value
            action_counts[key] = action_counts.get(key, 0) + 1
        most_common = max(action_counts, key=action_counts.get)

        # Find the first result that has this action for detail
        for a in actions:
            if a.action.value == most_common:
                return AgentAction(
                    action=a.action,
                    magnitude=a.magnitude,
                    detail=a.detail,
                )
        return actions[0]

    agent_actions = AgentActions(
        hedge_fund=_most_common_action(run_results, lambda aa: aa.hedge_fund),
        market_maker=_most_common_action(run_results, lambda aa: aa.market_maker),
        etf=_most_common_action(run_results, lambda aa: aa.etf),
        onchain=_most_common_action(run_results, lambda aa: aa.onchain),
    )

    total_posts = sum(r.post_count for r in run_results)

    return SimulationSignal(
        timestamp=datetime.now(timezone.utc),
        symbol="BTCUSDT",
        direction_score=round(avg_direction, 4),
        cascade_probability=round(cascade_prob, 4),
        risk_level=risk_level,
        dominant_cascade_path=_map_cascade_path(dominant_path),
        agent_actions=agent_actions,
        simulation_metadata=SimulationMetadata(
            num_runs=n,
            consensus_rate=round(consensus, 4),
            seed_document_hash=seed_doc_hash,
            total_posts=total_posts,
        ),
        run_results=run_results,
    )


def run_multi(
    n: int = 5,
    max_rounds: int = 5,
    skip_collect: bool = True,
    use_llm: bool = True,
) -> SimulationSignal:
    """
    Run N simulations and return aggregated signal.

    This calls run_smartmoney_simulation.py N times, then extracts and aggregates.

    Args:
        n: Number of simulation runs
        max_rounds: Max rounds per simulation
        skip_collect: Skip data collection (use cached snapshot)
        use_llm: Use LLM for parsing

    Returns:
        SimulationSignal
    """
    runner_script = os.path.join(ROOT_DIR, "run_smartmoney_simulation.py")
    venv_python = os.path.join(BACKEND_DIR, ".venv", "Scripts", "python.exe")
    if not os.path.exists(venv_python):
        venv_python = sys.executable

    db_paths = []
    seed_hash = ""
    run_times = []

    for i in range(n):
        print(f"\n{'='*40}")
        print(f"  Multi-run {i+1}/{n}")
        print(f"{'='*40}")

        sim_id = f"mr_{uuid.uuid4().hex[:8]}"
        sim_dir = os.path.join(ROOT_DIR, "simulations", sim_id)

        cmd = [
            venv_python, runner_script,
            "--max-rounds", str(max_rounds),
            "--sim-dir", sim_dir,
        ]
        if skip_collect:
            cmd.append("--skip-collect")

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"

        t0 = time.time()
        result = subprocess.run(
            cmd, cwd=ROOT_DIR, env=env,
            capture_output=False, timeout=600,
        )
        elapsed = time.time() - t0
        run_times.append(elapsed)

        if result.returncode != 0:
            logger.error(f"Run {i+1} failed with exit code {result.returncode}")
            continue

        db_path = os.path.join(sim_dir, "twitter_simulation.db")
        if os.path.exists(db_path):
            db_paths.append(db_path)

        # Get seed hash from first run
        if not seed_hash:
            seed_path = os.path.join(sim_dir, "seed_document.md")
            if os.path.exists(seed_path):
                with open(seed_path, "r", encoding="utf-8") as f:
                    seed_hash = hashlib.md5(f.read().encode()).hexdigest()

    if not db_paths:
        raise RuntimeError("All simulation runs failed")

    print(f"\n{'='*40}")
    print(f"  Extracting signals from {len(db_paths)} runs...")
    print(f"{'='*40}")

    signal = extract_signal_from_dbs(db_paths, seed_doc_hash=seed_hash, use_llm=use_llm)
    signal.simulation_metadata.avg_run_time_sec = round(sum(run_times) / len(run_times), 1)

    return signal


def save_signal(signal: SimulationSignal, output_path: str):
    """Save signal to JSON file."""
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(signal.model_dump_json(indent=2))
    print(f"Signal saved: {output_path}")
