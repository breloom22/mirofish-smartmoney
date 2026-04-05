"""
Storage: SQLite-based snapshot persistence.
- Stores MarketSnapshot as JSON blob
- 7-day retention with auto-cleanup
- History query for change-rate calculations
"""

import json
import os
import sqlite3
from datetime import datetime, timezone, timedelta
from typing import Optional

from .aggregator import MarketSnapshot
from . import config


class SnapshotStorage:
    """SQLite storage for MarketSnapshot data."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or config.SQLITE_DB_PATH
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        self._init_db()

    def _init_db(self):
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    data JSON NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_snapshots_ts
                ON snapshots(timestamp)
            """)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def save(self, snapshot: MarketSnapshot):
        """Save a snapshot to the database."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO snapshots (timestamp, data) VALUES (?, ?)",
                (snapshot.timestamp, json.dumps(snapshot.to_dict())),
            )
        self.cleanup_old()

    def get_latest(self) -> Optional[MarketSnapshot]:
        """Get the most recent snapshot."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT data FROM snapshots ORDER BY timestamp DESC LIMIT 1"
            ).fetchone()
        if row:
            return self._dict_to_snapshot(json.loads(row[0]))
        return None

    def get_at(self, target_time: datetime) -> Optional[MarketSnapshot]:
        """Get the snapshot closest to a given time."""
        ts = target_time.isoformat()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT data FROM snapshots ORDER BY ABS(julianday(timestamp) - julianday(?)) LIMIT 1",
                (ts,),
            ).fetchone()
        if row:
            return self._dict_to_snapshot(json.loads(row[0]))
        return None

    def get_history(self, hours: int = 24) -> list[MarketSnapshot]:
        """Get snapshots from the last N hours."""
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT data FROM snapshots WHERE timestamp > ? ORDER BY timestamp ASC",
                (cutoff,),
            ).fetchall()
        return [self._dict_to_snapshot(json.loads(r[0])) for r in rows]

    def count(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()
        return row[0] if row else 0

    def cleanup_old(self):
        """Remove snapshots older than retention period."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=config.DATA_RETENTION_DAYS)).isoformat()
        with self._connect() as conn:
            deleted = conn.execute(
                "DELETE FROM snapshots WHERE timestamp < ?", (cutoff,)
            ).rowcount
        if deleted:
            import logging
            logging.getLogger("storage").info(f"Cleaned up {deleted} old snapshots")

    def _dict_to_snapshot(self, d: dict) -> MarketSnapshot:
        snap = MarketSnapshot()
        for key, val in d.items():
            if hasattr(snap, key):
                setattr(snap, key, val)
        return snap
