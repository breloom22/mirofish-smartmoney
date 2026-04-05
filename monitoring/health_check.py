"""
Health Check
Monitors system health: last run time, data freshness, Neo4j status.
"""

import json
import logging
import os
import time
from datetime import datetime, timezone

logger = logging.getLogger("health")

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def check_health() -> dict:
    """Run all health checks and return status dict."""
    status = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "healthy": True,
        "checks": {},
    }

    # Check 1: Latest signal freshness
    signal_path = os.path.join(ROOT_DIR, "signals", "latest.json")
    if os.path.exists(signal_path):
        age_sec = time.time() - os.path.getmtime(signal_path)
        fresh = age_sec < 7200  # 2 hours
        status["checks"]["latest_signal"] = {
            "status": "ok" if fresh else "stale",
            "age_minutes": round(age_sec / 60, 1),
        }
        if not fresh:
            status["healthy"] = False
    else:
        status["checks"]["latest_signal"] = {"status": "missing"}
        status["healthy"] = False

    # Check 2: Market data freshness
    db_path = os.path.join(ROOT_DIR, "data", "market_snapshots.db")
    if os.path.exists(db_path):
        age_sec = time.time() - os.path.getmtime(db_path)
        fresh = age_sec < 7200
        status["checks"]["market_data"] = {
            "status": "ok" if fresh else "stale",
            "age_minutes": round(age_sec / 60, 1),
        }
        if not fresh:
            status["healthy"] = False
    else:
        status["checks"]["market_data"] = {"status": "missing"}

    # Check 3: Neo4j connectivity (if configured)
    try:
        import subprocess
        result = subprocess.run(
            ["docker", "ps", "--filter", "name=neo4j", "--format", "{{.Status}}"],
            capture_output=True, text=True, timeout=5,
        )
        if result.stdout.strip():
            status["checks"]["neo4j"] = {"status": "running", "detail": result.stdout.strip()}
        else:
            status["checks"]["neo4j"] = {"status": "not_running"}
    except Exception:
        status["checks"]["neo4j"] = {"status": "unknown"}

    # Check 4: Disk space
    try:
        import shutil
        usage = shutil.disk_usage(ROOT_DIR)
        free_gb = usage.free / (1024**3)
        status["checks"]["disk"] = {
            "status": "ok" if free_gb > 1 else "low",
            "free_gb": round(free_gb, 2),
        }
        if free_gb < 1:
            status["healthy"] = False
    except Exception:
        pass

    return status


if __name__ == "__main__":
    result = check_health()
    print(json.dumps(result, indent=2))
