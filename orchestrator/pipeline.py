"""
Pipeline
Full end-to-end pipeline: Data Collection -> Seed Doc -> N Simulations -> Signal Extraction -> Alert

Usage:
    from orchestrator.pipeline import run_pipeline
    signal = run_pipeline(num_runs=5, max_rounds=5)
"""

import hashlib
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
sys.path.insert(0, ROOT_DIR)
sys.path.insert(0, BACKEND_DIR)

from dotenv import load_dotenv
load_dotenv(os.path.join(BACKEND_DIR, ".env"), override=True)

logger = logging.getLogger("pipeline")


def run_pipeline(
    num_runs: int = 5,
    max_rounds: int = 5,
    skip_collect: bool = False,
    use_llm_parse: bool = True,
    signal_dir: str = None,
) -> dict:
    """
    Execute the full Smart Money simulation pipeline.

    Steps:
        1. Collect market data (or use cached)
        2. Generate seed document
        3. Run N OASIS simulations
        4. Parse + extract signals from each run
        5. Aggregate into final signal
        6. Save + alert if needed

    Args:
        num_runs: Number of simulation runs for consensus
        max_rounds: Max OASIS rounds per simulation
        skip_collect: Use cached market snapshot
        use_llm_parse: Use LLM for output parsing (vs keyword fallback)
        signal_dir: Directory for signal output (default: signals/)

    Returns:
        Signal dict (JSON-serializable)
    """
    t_start = time.time()
    signal_dir = signal_dir or os.path.join(ROOT_DIR, "signals")
    os.makedirs(signal_dir, exist_ok=True)

    logger.info("=" * 60)
    logger.info("Smart Money Pipeline — Starting")
    logger.info(f"  runs={num_runs}, max_rounds={max_rounds}, skip_collect={skip_collect}")
    logger.info("=" * 60)

    # ── Step 1: Data Collection ──────────────────────────────────────────────
    logger.info("[1/5] Collecting market data...")
    snapshot = _collect_data(skip_collect)
    logger.info(f"  Funding={snapshot.funding_rate}, OI={snapshot.oi_total}, "
                f"MaxPain={snapshot.max_pain}, ETF={snapshot.btc_etf_net_flow_usd}")

    # ── Step 2: Seed Document ────────────────────────────────────────────────
    logger.info("[2/5] Generating seed document...")
    seed_doc = _generate_seed(snapshot)
    seed_hash = hashlib.md5(seed_doc.encode()).hexdigest()
    logger.info(f"  Length={len(seed_doc)} chars, hash={seed_hash[:12]}")

    # ── Step 3: Multi-Run Simulation ─────────────────────────────────────────
    logger.info(f"[3/5] Running {num_runs} simulations (max_rounds={max_rounds})...")
    from signal_extractor.multi_run import run_multi
    signal = run_multi(
        n=num_runs,
        max_rounds=max_rounds,
        skip_collect=True,  # Already collected above
        use_llm=use_llm_parse,
    )

    # ── Step 4: Save Signal ──────────────────────────────────────────────────
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    signal_path = os.path.join(signal_dir, f"signal_{ts}.json")
    from signal_extractor.multi_run import save_signal
    save_signal(signal, signal_path)

    # Also save as latest.json for easy access
    latest_path = os.path.join(signal_dir, "latest.json")
    save_signal(signal, latest_path)

    # ── Step 5: Alert ────────────────────────────────────────────────────────
    logger.info(f"[5/5] Signal: Direction={signal.direction_score:.4f}, "
                f"Cascade={signal.cascade_probability:.2f}, Risk={signal.risk_level}")

    if signal.risk_level >= 4:
        _send_alert(signal)

    elapsed = time.time() - t_start
    logger.info(f"Pipeline completed in {elapsed:.1f}s")
    logger.info(f"  Signal saved: {signal_path}")

    return json.loads(signal.model_dump_json())


def _collect_data(skip_collect: bool):
    """Collect or load cached market data."""
    from data_collector.aggregator import Aggregator
    from data_collector.storage import SnapshotStorage

    storage = SnapshotStorage(db_path=os.path.join(ROOT_DIR, "data", "market_snapshots.db"))

    if skip_collect:
        snapshot = storage.get_latest()
        if snapshot:
            logger.info(f"  Using cached snapshot: {snapshot.timestamp}")
            return snapshot
        logger.info("  No cache, collecting fresh data...")

    agg = Aggregator()
    snapshot = agg.collect_all()
    storage.save(snapshot)
    return snapshot


def _generate_seed(snapshot):
    """Generate seed document from snapshot."""
    from seed_generator.generator import generate_seed_document
    from seed_generator.validator import validate

    doc = generate_seed_document(snapshot)
    result = validate(doc)

    if result.warnings:
        for w in result.warnings:
            logger.warning(f"  Seed warning: {w}")

    return doc


def _send_alert(signal):
    """Send alert for high-risk signals."""
    try:
        from monitoring.alerts import send_telegram_alert
        send_telegram_alert(signal)
    except Exception as e:
        logger.warning(f"Alert failed: {e}")


# ── CLI entry point ──────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    parser = argparse.ArgumentParser(description="Smart Money Pipeline")
    parser.add_argument("--runs", type=int, default=5, help="Number of simulation runs")
    parser.add_argument("--max-rounds", type=int, default=5, help="Max rounds per simulation")
    parser.add_argument("--skip-collect", action="store_true", help="Use cached snapshot")
    parser.add_argument("--no-llm-parse", action="store_true", help="Use keyword parsing instead of LLM")
    args = parser.parse_args()

    result = run_pipeline(
        num_runs=args.runs,
        max_rounds=args.max_rounds,
        skip_collect=args.skip_collect,
        use_llm_parse=not args.no_llm_parse,
    )

    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    from signal_extractor.risk_classifier import risk_label
    print(f"\n{'='*60}")
    print(f"FINAL SIGNAL")
    print(f"  Direction:  {result['direction_score']:.4f}")
    print(f"  Cascade:    {result['cascade_probability']:.2f}")
    print(f"  Risk Level: {result['risk_level']} - {risk_label(result['risk_level'])}")
    print(f"{'='*60}")
