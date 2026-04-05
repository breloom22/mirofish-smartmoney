"""
Backtest Runner
Orchestrates: build snapshot → generate seed → run N simulations → extract signal.

Calls existing pipeline functions in-process to avoid modifying the original code.
Config generation logic is replicated from run_smartmoney_simulation.py:84-179.
"""

import hashlib
import json
import logging
import os
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
sys.path.insert(0, ROOT_DIR)
sys.path.insert(0, BACKEND_DIR)

from dotenv import load_dotenv
load_dotenv(os.path.join(BACKEND_DIR, ".env"), override=True)

from backtest.events import HistoricalEvent
from backtest.snapshot_builder import build_snapshot

logger = logging.getLogger(__name__)


@dataclass
class EventBacktestResult:
    """Result of running simulations for a single historical event."""
    event: HistoricalEvent
    signal: Optional[dict] = None        # SimulationSignal as dict
    seed_doc: str = ""
    seed_doc_hash: str = ""
    db_paths: list = field(default_factory=list)
    run_times: list = field(default_factory=list)
    error: str = ""


def run_single_event(
    event: HistoricalEvent,
    n_runs: int = 3,
    max_rounds: int = 5,
    fetch_api: bool = True,
    use_llm_parse: bool = True,
) -> EventBacktestResult:
    """Run N simulations for a single historical event and extract signal.

    Args:
        event: Historical event definition
        n_runs: Number of simulation runs for consensus
        max_rounds: Max OASIS simulation rounds per run
        fetch_api: Whether to fetch historical API data
        use_llm_parse: Whether to use LLM for signal parsing

    Returns:
        EventBacktestResult with signal and metadata
    """
    result = EventBacktestResult(event=event)

    # Step 1: Build MarketSnapshot
    print(f"\n  [1/4] Building snapshot for {event.name}...")
    snapshot = build_snapshot(event, fetch_api=fetch_api)

    # Step 2: Generate seed document
    print(f"  [2/4] Generating seed document...")
    from seed_generator.generator import generate_seed_document
    from seed_generator.validator import validate

    seed_doc = generate_seed_document(snapshot)
    validation = validate(seed_doc)
    result.seed_doc = seed_doc
    result.seed_doc_hash = hashlib.md5(seed_doc.encode()).hexdigest()

    print(f"         {validation.length} chars, valid={validation.valid}")
    if not validation.valid:
        result.error = f"Invalid seed document: {validation.warnings}"
        return result

    # Step 3: Run N simulations
    print(f"  [3/4] Running {n_runs} simulations (max_rounds={max_rounds})...")
    db_paths = []

    for i in range(n_runs):
        sim_id = f"bt_{event.event_id}_{i}"
        sim_dir = os.path.join(ROOT_DIR, "simulations", sim_id)
        os.makedirs(sim_dir, exist_ok=True)

        # Save seed document
        with open(os.path.join(sim_dir, "seed_document.md"), "w", encoding="utf-8") as f:
            f.write(seed_doc)

        # Generate agent profiles (reuse existing functions)
        from agent_presets.preset_loader import (
            generate_twitter_csv, generate_reddit_json,
            summary, generate_agent_configs,
        )
        generate_twitter_csv(os.path.join(sim_dir, "twitter_profiles.csv"))
        generate_reddit_json(os.path.join(sim_dir, "reddit_profiles.json"))
        agent_counts = summary()

        # Generate config
        # Replicated from run_smartmoney_simulation.py:84-127
        config_path = _build_config(sim_dir, seed_doc, agent_counts, max_rounds, sim_id)

        # Run OASIS simulation
        t0 = time.time()
        success = _run_oasis_simulation(config_path, max_rounds)
        elapsed = time.time() - t0
        result.run_times.append(elapsed)

        db_path = os.path.join(sim_dir, "twitter_simulation.db")
        if success and os.path.exists(db_path):
            db_paths.append(db_path)
            print(f"         Run {i+1}/{n_runs}: OK ({elapsed:.1f}s)")
        else:
            print(f"         Run {i+1}/{n_runs}: FAILED ({elapsed:.1f}s)")

    result.db_paths = db_paths

    if not db_paths:
        result.error = "All simulation runs failed"
        return result

    # Step 4: Extract signal
    print(f"  [4/4] Extracting signal from {len(db_paths)} runs...")
    from signal_extractor.multi_run import extract_signal_from_dbs

    try:
        signal = extract_signal_from_dbs(
            db_paths,
            seed_doc_hash=result.seed_doc_hash,
            use_llm=use_llm_parse,
        )
        result.signal = json.loads(signal.model_dump_json())
    except Exception as e:
        result.error = f"Signal extraction failed: {e}"
        logger.error(result.error)

    return result


def dry_run_event(event: HistoricalEvent, fetch_api: bool = True) -> dict:
    """Build snapshot and seed document without running simulations.

    Returns dict with snapshot summary and seed doc stats.
    """
    snapshot = build_snapshot(event, fetch_api=fetch_api)

    from seed_generator.generator import generate_seed_document
    from seed_generator.validator import validate

    seed_doc = generate_seed_document(snapshot)
    validation = validate(seed_doc)

    # Count non-None fields in snapshot
    filled = sum(
        1 for f in snapshot.__dataclass_fields__
        if f != "timestamp" and getattr(snapshot, f) is not None
    )
    total = len(snapshot.__dataclass_fields__) - 1

    return {
        "event_id": event.event_id,
        "name": event.name,
        "date": event.date,
        "snapshot_fields_filled": f"{filled}/{total}",
        "seed_doc_length": validation.length,
        "seed_doc_valid": validation.valid,
        "seed_doc_warnings": validation.warnings,
        "funding_rate": snapshot.funding_rate,
        "oi_total": snapshot.oi_total,
        "max_pain": snapshot.max_pain,
        "etf_flow": snapshot.btc_etf_net_flow_usd,
        "tvl": snapshot.total_lending_tvl,
    }


# ── Config Generation (replicated from run_smartmoney_simulation.py:84-179) ──

def _build_config(sim_dir: str, seed_doc: str, agent_counts: dict,
                  max_rounds: int, simulation_id: str) -> str:
    """Generate simulation_config.json.

    Replicates run_smartmoney_simulation.py step4_generate_config (lines 84-127)
    and _generate_initial_posts (lines 130-179).
    """
    from agent_presets.preset_loader import generate_agent_configs

    agent_configs = generate_agent_configs()
    for cfg in agent_configs:
        cfg["active_hours"] = list(range(0, 24))

    config = {
        "simulation_id": simulation_id,
        "llm_model": os.environ.get("LLM_MODEL_NAME", "deepseek-chat"),
        "time_config": {
            "total_simulation_hours": 48,
            "minutes_per_round": 60,
            "agents_per_hour_min": 8,
            "agents_per_hour_max": agent_counts["total"],
            "peak_hours": list(range(13, 22)),
            "peak_activity_multiplier": 1.5,
            "off_peak_hours": [0, 1, 2, 3, 4, 5],
            "off_peak_activity_multiplier": 0.5,
        },
        "agent_configs": agent_configs,
        "event_config": {
            "initial_posts": _build_initial_posts(seed_doc, agent_counts),
        },
    }

    config_path = os.path.join(sim_dir, "simulation_config.json")
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)

    return config_path


def _build_initial_posts(seed_doc: str, agent_counts: dict) -> list:
    """Create initial posts that inject market context.

    Replicates run_smartmoney_simulation.py _generate_initial_posts (lines 130-179).
    """
    posts = []
    agent_id = 0

    posts.append({
        "poster_agent_id": agent_id,
        "content": (
            "MARKET UPDATE: Current BTC derivatives data shows funding rate is "
            f"{'elevated' if 'overheated' in seed_doc else 'neutral to low'}. "
            "Open Interest levels and liquidation data suggest we need to monitor "
            "drawdown limits carefully. All risk officers review positions."
        ),
    })

    mm_start = agent_counts["hedge_fund"]
    posts.append({
        "poster_agent_id": mm_start,
        "content": (
            "OPTIONS DESK: Nearest BTC options expiry approaching. "
            "Gamma hedging activity will intensify. Delta-neutral rebalancing "
            "in progress. All desks maintain strict delta limits."
        ),
    })

    etf_start = mm_start + agent_counts["market_maker"]
    posts.append({
        "poster_agent_id": etf_start,
        "content": (
            "ETF FLOW REPORT: Processing daily creation/redemption orders. "
            "All flows executed mechanically per fund mandate. "
            "No discretionary positions taken."
        ),
    })

    onchain_start = etf_start + agent_counts["etf"]
    posts.append({
        "poster_agent_id": onchain_start,
        "content": (
            "PROTOCOL STATUS: Monitoring collateral health factors across all positions. "
            "Liquidation engine operational. Any position with HF < 1.0 will be "
            "liquidated automatically. Current TVL and risk levels within parameters."
        ),
    })

    return posts


def _run_oasis_simulation(config_path: str, max_rounds: int) -> bool:
    """Run OASIS Twitter simulation via subprocess.

    Replicates run_smartmoney_simulation.py step5_run_simulation (lines 182-229).
    """
    sim_dir = os.path.dirname(config_path)
    script_path = os.path.join(BACKEND_DIR, "scripts", "run_twitter_simulation.py")

    if not os.path.exists(script_path):
        logger.error(f"Simulation script not found: {script_path}")
        return False

    venv_python = os.path.join(BACKEND_DIR, ".venv", "Scripts", "python.exe")
    if not os.path.exists(venv_python):
        venv_python = sys.executable

    cmd = [
        venv_python, script_path,
        "--config", config_path,
        "--max-rounds", str(max_rounds),
        "--no-wait",
    ]

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"

    try:
        result = subprocess.run(
            cmd, cwd=sim_dir, env=env,
            capture_output=True, timeout=600,
        )
        return result.returncode == 0
    except subprocess.TimeoutExpired:
        logger.error("Simulation timed out (600s)")
        return False
    except Exception as e:
        logger.error(f"Simulation error: {e}")
        return False
