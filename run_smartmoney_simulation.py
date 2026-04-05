"""
Smart Money Simulation Runner
End-to-end: Data Collection -> Seed Document -> Preset Agents -> OASIS Simulation

Usage:
    python run_smartmoney_simulation.py [--max-rounds 20] [--sim-dir simulations/test]
"""

import argparse
import json
import os
import sys
import time
import uuid

# Paths
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
sys.path.insert(0, ROOT_DIR)
sys.path.insert(0, BACKEND_DIR)

from dotenv import load_dotenv
load_dotenv(os.path.join(BACKEND_DIR, ".env"), override=True)


def step1_collect_data():
    """Collect live market data from all sources."""
    print("\n[Step 1/5] Collecting market data...")
    t0 = time.time()

    from data_collector.aggregator import Aggregator
    from data_collector.storage import SnapshotStorage

    agg = Aggregator()
    snapshot = agg.collect_all()

    storage = SnapshotStorage(db_path=os.path.join(ROOT_DIR, "data", "market_snapshots.db"))
    storage.save(snapshot)

    print(f"  Data collected in {time.time()-t0:.1f}s")
    print(f"  Funding: {snapshot.funding_rate}, OI: {snapshot.oi_total}, "
          f"MaxPain: {snapshot.max_pain}, ETF flow: {snapshot.btc_etf_net_flow_usd}")
    return snapshot


def step2_generate_seed(snapshot):
    """Generate seed document from market snapshot."""
    print("\n[Step 2/5] Generating seed document...")

    from seed_generator.generator import generate_seed_document
    from seed_generator.validator import validate

    doc = generate_seed_document(snapshot)
    result = validate(doc)

    print(f"  Seed document: {result.length} chars, valid={result.valid}")
    if result.warnings:
        for w in result.warnings:
            print(f"  WARNING: {w}")
    return doc


def step3_setup_agents(sim_dir: str):
    """Generate preset agent profile files."""
    print("\n[Step 3/5] Setting up agent presets...")

    from agent_presets.preset_loader import generate_twitter_csv, generate_reddit_json, summary

    counts = summary()
    print(f"  Agents: {counts['total']} total "
          f"(HF:{counts['hedge_fund']}, MM:{counts['market_maker']}, "
          f"ETF:{counts['etf']}, Onchain:{counts['onchain_protocol']})")

    csv_path = os.path.join(sim_dir, "twitter_profiles.csv")
    json_path = os.path.join(sim_dir, "reddit_profiles.json")

    n_tw = generate_twitter_csv(csv_path)
    n_rd = generate_reddit_json(json_path)
    print(f"  Twitter CSV: {n_tw} profiles -> {csv_path}")
    print(f"  Reddit JSON: {n_rd} profiles -> {json_path}")
    return counts


def step4_generate_config(sim_dir: str, seed_doc: str, agent_counts: dict,
                          max_rounds: int, simulation_id: str):
    """Generate simulation_config.json."""
    print("\n[Step 4/5] Generating simulation config...")

    from agent_presets.preset_loader import generate_agent_configs

    agent_configs = generate_agent_configs()

    # Add active hours for all agents (24h market)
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
            "peak_hours": list(range(13, 22)),   # UTC 13-22 = US market hours
            "peak_activity_multiplier": 1.5,
            "off_peak_hours": [0, 1, 2, 3, 4, 5],
            "off_peak_activity_multiplier": 0.5,
        },

        "agent_configs": agent_configs,

        "event_config": {
            "initial_posts": _generate_initial_posts(seed_doc, agent_counts),
        },
    }

    config_path = os.path.join(sim_dir, "simulation_config.json")
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)

    total_rounds = (config["time_config"]["total_simulation_hours"] * 60) // config["time_config"]["minutes_per_round"]
    effective_rounds = min(total_rounds, max_rounds) if max_rounds else total_rounds
    print(f"  Config: {effective_rounds} rounds, {agent_counts['total']} agents")
    print(f"  Saved: {config_path}")
    return config_path


def _generate_initial_posts(seed_doc: str, agent_counts: dict) -> list:
    """Create initial posts that inject market context into the simulation."""
    posts = []
    agent_id = 0

    # First hedge fund posts the market status
    posts.append({
        "poster_agent_id": agent_id,
        "content": (
            "MARKET UPDATE: Current BTC derivatives data shows funding rate is "
            f"{'elevated' if 'overheated' in seed_doc else 'neutral to low'}. "
            "Open Interest levels and liquidation data suggest we need to monitor "
            "drawdown limits carefully. All risk officers review positions."
        ),
    })

    # First market maker posts options context
    mm_start = agent_counts["hedge_fund"]
    posts.append({
        "poster_agent_id": mm_start,
        "content": (
            "OPTIONS DESK: Nearest BTC options expiry approaching. "
            "Gamma hedging activity will intensify. Delta-neutral rebalancing "
            "in progress. All desks maintain strict delta limits."
        ),
    })

    # ETF posts flow data
    etf_start = mm_start + agent_counts["market_maker"]
    posts.append({
        "poster_agent_id": etf_start,
        "content": (
            "ETF FLOW REPORT: Processing daily creation/redemption orders. "
            "All flows executed mechanically per fund mandate. "
            "No discretionary positions taken."
        ),
    })

    # On-chain posts liquidation levels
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


def step5_run_simulation(config_path: str, max_rounds: int):
    """Run the OASIS Twitter simulation."""
    print("\n[Step 5/5] Running OASIS simulation...")
    print(f"  Max rounds: {max_rounds}")

    sim_dir = os.path.dirname(config_path)
    script_path = os.path.join(BACKEND_DIR, "scripts", "run_twitter_simulation.py")

    if not os.path.exists(script_path):
        print(f"  ERROR: Simulation script not found: {script_path}")
        return False

    import subprocess

    # Find the venv python
    venv_python = os.path.join(BACKEND_DIR, ".venv", "Scripts", "python.exe")
    if not os.path.exists(venv_python):
        venv_python = sys.executable

    cmd = [
        venv_python,
        script_path,
        "--config", config_path,
        "--max-rounds", str(max_rounds),
        "--no-wait",
    ]

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"

    print(f"  Command: {' '.join(cmd[-4:])}")
    print(f"  Working dir: {sim_dir}")
    print()

    t0 = time.time()
    result = subprocess.run(
        cmd,
        cwd=sim_dir,
        env=env,
        capture_output=False,
        timeout=3600,  # 1 hour max
    )
    elapsed = time.time() - t0

    print(f"\n  Simulation {'completed' if result.returncode == 0 else 'FAILED'} "
          f"in {elapsed:.1f}s (exit code: {result.returncode})")
    return result.returncode == 0


def main():
    parser = argparse.ArgumentParser(description="Smart Money Simulation Runner")
    parser.add_argument("--max-rounds", type=int, default=20,
                        help="Maximum simulation rounds (default: 20)")
    parser.add_argument("--sim-dir", type=str, default=None,
                        help="Simulation output directory")
    parser.add_argument("--skip-collect", action="store_true",
                        help="Skip data collection (use cached snapshot)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Prepare everything but don't run simulation")
    args = parser.parse_args()

    simulation_id = f"sm_{uuid.uuid4().hex[:8]}"
    sim_dir = args.sim_dir or os.path.join(ROOT_DIR, "simulations", simulation_id)
    os.makedirs(sim_dir, exist_ok=True)

    print("=" * 60)
    print("MiroFish Smart Money Simulation")
    print(f"  Simulation ID: {simulation_id}")
    print(f"  Output dir: {sim_dir}")
    print(f"  Max rounds: {args.max_rounds}")
    print("=" * 60)

    # Step 1: Collect data
    if args.skip_collect:
        from data_collector.storage import SnapshotStorage
        storage = SnapshotStorage(db_path=os.path.join(ROOT_DIR, "data", "market_snapshots.db"))
        snapshot = storage.get_latest()
        if not snapshot:
            print("No cached snapshot found, collecting fresh data...")
            snapshot = step1_collect_data()
        else:
            print(f"\n[Step 1/5] Using cached snapshot: {snapshot.timestamp}")
    else:
        snapshot = step1_collect_data()

    # Step 2: Generate seed document
    seed_doc = step2_generate_seed(snapshot)

    # Save seed document for reference
    with open(os.path.join(sim_dir, "seed_document.md"), "w", encoding="utf-8") as f:
        f.write(seed_doc)

    # Step 3: Setup agents
    agent_counts = step3_setup_agents(sim_dir)

    # Step 4: Generate config
    config_path = step4_generate_config(
        sim_dir, seed_doc, agent_counts, args.max_rounds, simulation_id
    )

    if args.dry_run:
        print("\n[DRY RUN] Simulation prepared but not executed.")
        print(f"  To run manually: python backend/scripts/run_twitter_simulation.py "
              f"--config {config_path} --max-rounds {args.max_rounds} --no-wait")
        return

    # Step 5: Run simulation
    success = step5_run_simulation(config_path, args.max_rounds)

    print("\n" + "=" * 60)
    print(f"Simulation {'COMPLETED' if success else 'FAILED'}")
    print(f"  Output: {sim_dir}")
    print("=" * 60)


if __name__ == "__main__":
    main()
