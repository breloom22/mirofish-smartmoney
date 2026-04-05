"""
Key Historical Event Mini-Backtest Runner

Usage:
    python -m backtest.run_backtest                          # run all events
    python -m backtest.run_backtest --events crash           # crash events only
    python -m backtest.run_backtest --event-id luna_collapse # single event
    python -m backtest.run_backtest --dry-run                # build snapshots only
    python -m backtest.run_backtest --fetch-only             # cache API data only
    python -m backtest.run_backtest --n-runs 3 --max-rounds 5
"""

import argparse
import logging
import os
import sys
import time

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)
sys.path.insert(0, os.path.join(ROOT_DIR, "backend"))

from backtest.events import (
    ALL_EVENTS, CRASH_EVENTS, BULLISH_EVENTS, CALM_EVENTS, EXPIRY_EVENTS, get_event,
)
from backtest.runner import run_single_event, dry_run_event
from backtest.calibration import compute_calibration
from backtest.report_generator import generate_report

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(message)s",
    datefmt="%H:%M:%S",
)


def _select_events(events_filter: str, event_id: str = None):
    """Select events based on CLI arguments."""
    if event_id:
        return [get_event(event_id)]

    mapping = {
        "all": ALL_EVENTS,
        "crash": CRASH_EVENTS,
        "bullish": BULLISH_EVENTS,
        "calm": CALM_EVENTS,
        "expiry": EXPIRY_EVENTS,
    }
    return mapping.get(events_filter, ALL_EVENTS)


def main():
    parser = argparse.ArgumentParser(
        description="MiroFish Smart Money - Key Historical Event Backtest"
    )
    parser.add_argument(
        "--events", default="all",
        choices=["all", "crash", "bullish", "calm", "expiry"],
        help="Event category to backtest (default: all)",
    )
    parser.add_argument(
        "--event-id", type=str, default=None,
        help="Run single event by ID (e.g., luna_collapse)",
    )
    parser.add_argument(
        "--n-runs", type=int, default=3,
        help="Number of simulation runs per event (default: 3)",
    )
    parser.add_argument(
        "--max-rounds", type=int, default=5,
        help="Max OASIS simulation rounds per run (default: 5)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Build snapshots and seed documents only, don't run simulations",
    )
    parser.add_argument(
        "--fetch-only", action="store_true",
        help="Fetch and cache historical API data only",
    )
    parser.add_argument(
        "--no-api", action="store_true",
        help="Skip API fetching, use manual overrides only",
    )
    parser.add_argument(
        "--no-llm-parse", action="store_true",
        help="Use keyword parsing instead of LLM for signal extraction",
    )
    args = parser.parse_args()

    events = _select_events(args.events, args.event_id)

    print("=" * 60)
    print("MiroFish Smart Money - Historical Event Backtest")
    print(f"  Events: {len(events)}")
    print(f"  Runs per event: {args.n_runs}")
    print(f"  Max rounds: {args.max_rounds}")
    print(f"  Mode: {'dry-run' if args.dry_run else 'fetch-only' if args.fetch_only else 'full'}")
    print("=" * 60)

    # ── Fetch-only mode ──
    if args.fetch_only:
        from backtest.historical_fetcher import fetch_historical_data
        for event in events:
            print(f"\nFetching: {event.name} ({event.date})...")
            data = fetch_historical_data(event.timestamp_utc)
            print(f"  Cached {len(data)} fields")
        print("\nDone. Cached data in backtest/cache/")
        return

    # ── Dry-run mode ──
    if args.dry_run:
        print("\n--- Dry Run: Snapshot + Seed Document Validation ---\n")
        for event in events:
            print(f"\n{event.name} ({event.date})")
            result = dry_run_event(event, fetch_api=not args.no_api)
            print(f"  Fields: {result['snapshot_fields_filled']}")
            print(f"  Seed: {result['seed_doc_length']} chars, valid={result['seed_doc_valid']}")
            if result['seed_doc_warnings']:
                for w in result['seed_doc_warnings']:
                    print(f"  WARNING: {w}")
            print(f"  Key data: funding={result['funding_rate']}, OI={result['oi_total']}, "
                  f"MaxPain={result['max_pain']}, ETF={result['etf_flow']}, TVL={result['tvl']}")
        print("\nDry run complete.")
        return

    # ── Full backtest ──
    t_start = time.time()
    results = []

    for i, event in enumerate(events):
        print(f"\n{'=' * 60}")
        print(f"  [{i+1}/{len(events)}] {event.name} ({event.date})")
        print(f"{'=' * 60}")

        result = run_single_event(
            event,
            n_runs=args.n_runs,
            max_rounds=args.max_rounds,
            fetch_api=not args.no_api,
            use_llm_parse=not args.no_llm_parse,
        )
        results.append(result)

        if result.error:
            print(f"\n  ERROR: {result.error}")
        elif result.signal:
            sig = result.signal
            actual = event.actual_outcome
            actual_ret = (actual.btc_price_24h_after - actual.btc_price_at_event) / actual.btc_price_at_event * 100
            print(f"\n  Signal: direction={sig['direction_score']:+.3f}, "
                  f"cascade={sig['cascade_probability']:.2f}, risk={sig['risk_level']}")
            print(f"  Actual: 24h return={actual_ret:+.1f}%, "
                  f"cascade={'Yes' if actual.actual_cascade_occurred else 'No'}, "
                  f"severity={actual.severity}")

    elapsed = time.time() - t_start

    # ── Calibration analysis ──
    valid_results = [r for r in results if r.signal and not r.error]
    if valid_results:
        print(f"\n{'=' * 60}")
        print(f"  Computing calibration from {len(valid_results)} events...")
        print(f"{'=' * 60}")

        cal_report = compute_calibration(valid_results)
        generate_report(cal_report, valid_results)

        print(f"\n--- Calibration Summary ---")
        print(f"  Cascade factor: {cal_report.cascade_calibration_factor:.3f}")
        print(f"  Direction accuracy: {cal_report.direction_accuracy:.0%}")
        print(f"  Direction correlation: r={cal_report.direction_correlation:.3f}")
        print(f"  Risk accuracy: {cal_report.risk_accuracy:.0%}")
        print(f"\n  Recommendations:")
        for rec in cal_report.recommendations:
            print(f"    - {rec}")
    else:
        print("\nNo valid results for calibration analysis.")

    print(f"\nTotal time: {elapsed:.0f}s ({elapsed/60:.1f}min)")
    print(f"Events: {len(events)}, Successful: {len(valid_results)}, "
          f"Failed: {len(events) - len(valid_results)}")


if __name__ == "__main__":
    main()
