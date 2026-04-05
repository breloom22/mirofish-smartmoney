"""
Scheduler
APScheduler-based scheduler for periodic and triggered pipeline runs.

Schedule:
  - Regular: every 1 hour
  - Option expiry: every 15 min when within 48h of expiry
  - Trigger: immediate on OI spike / liquidation spike / stablecoin depeg

Usage:
    python -m orchestrator.scheduler
"""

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

logger = logging.getLogger("scheduler")

# Global lock to prevent concurrent pipeline runs
_running = False


def _is_near_option_expiry() -> bool:
    """Check if we're within 48h of a major BTC options expiry (Deribit: every Friday 08:00 UTC)."""
    now = datetime.now(timezone.utc)
    # Deribit BTC options expire every Friday at 08:00 UTC
    days_until_friday = (4 - now.weekday()) % 7
    if days_until_friday == 0 and now.hour >= 8:
        days_until_friday = 7
    hours_until_expiry = days_until_friday * 24 + (8 - now.hour)
    return hours_until_expiry <= 48


def scheduled_run():
    """Run the pipeline on schedule. Skips if another run is in progress."""
    global _running
    if _running:
        logger.info("Pipeline already running, skipping scheduled run")
        return

    _running = True
    try:
        from orchestrator.pipeline import run_pipeline
        logger.info(f"Scheduled run starting at {datetime.now(timezone.utc).isoformat()}")
        result = run_pipeline(
            num_runs=5,
            max_rounds=5,
            skip_collect=False,
            use_llm_parse=True,
        )
        logger.info(f"Scheduled run complete: Risk={result['risk_level']}, "
                     f"Dir={result['direction_score']:.4f}")
    except Exception as e:
        logger.error(f"Scheduled run failed: {e}", exc_info=True)
        try:
            from monitoring.alerts import send_error_alert
            send_error_alert(f"Pipeline run failed: {e}")
        except Exception:
            pass
    finally:
        _running = False


def trigger_check_and_run():
    """Check for triggers and run pipeline immediately if any fire."""
    global _running
    if _running:
        return

    from orchestrator.trigger_detector import TriggerDetector
    detector = TriggerDetector()
    triggers = detector.check_from_db()

    if triggers:
        logger.warning(f"Trigger detected: {triggers}")
        _running = True
        try:
            from orchestrator.pipeline import run_pipeline
            result = run_pipeline(
                num_runs=3,  # Fewer runs for urgent triggers
                max_rounds=5,
                skip_collect=False,
                use_llm_parse=True,
            )
            logger.info(f"Trigger run complete: Risk={result['risk_level']}")
        except Exception as e:
            logger.error(f"Trigger run failed: {e}", exc_info=True)
        finally:
            _running = False


def start_scheduler():
    """Start the APScheduler with all jobs."""
    try:
        from apscheduler.schedulers.blocking import BlockingScheduler
        from apscheduler.triggers.interval import IntervalTrigger
    except ImportError:
        logger.error("apscheduler not installed. Install with: pip install apscheduler")
        logger.info("Falling back to simple loop scheduler...")
        _simple_loop()
        return

    scheduler = BlockingScheduler()

    # Regular run: every 1 hour
    scheduler.add_job(
        scheduled_run,
        IntervalTrigger(hours=1),
        id="regular_run",
        name="Regular pipeline run (1h)",
        max_instances=1,
    )

    # Trigger check: every 5 minutes
    scheduler.add_job(
        trigger_check_and_run,
        IntervalTrigger(minutes=5),
        id="trigger_check",
        name="Trigger check (5min)",
        max_instances=1,
    )

    # Option expiry check: switch to 15min interval when near expiry
    def expiry_aware_run():
        if _is_near_option_expiry():
            logger.info("Near option expiry — running high-frequency simulation")
            scheduled_run()

    scheduler.add_job(
        expiry_aware_run,
        IntervalTrigger(minutes=15),
        id="expiry_run",
        name="Option expiry high-freq run (15min)",
        max_instances=1,
    )

    logger.info("Scheduler started with jobs:")
    logger.info("  - Regular run: every 1 hour")
    logger.info("  - Trigger check: every 5 minutes")
    logger.info("  - Option expiry run: every 15 minutes (when within 48h)")

    # Run once immediately on start
    scheduled_run()

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped")
        scheduler.shutdown()


def _simple_loop():
    """Fallback simple loop when APScheduler is not available."""
    logger.info("Starting simple loop scheduler (1h interval)")
    while True:
        try:
            scheduled_run()
        except Exception as e:
            logger.error(f"Loop run failed: {e}")
        time.sleep(3600)  # 1 hour


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(
                os.path.join(ROOT_DIR, "logs", "scheduler.log"),
                encoding="utf-8",
            ) if os.path.exists(os.path.join(ROOT_DIR, "logs")) else logging.StreamHandler(),
        ],
    )
    start_scheduler()
