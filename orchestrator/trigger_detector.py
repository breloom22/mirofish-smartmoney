"""
Trigger Detector
Monitors market data for non-scheduled triggers that should fire an immediate simulation run.

Triggers (Design Doc Section 5):
  - OI 4h change > ±8%
  - Forced liquidations 1h volume > $50M
  - Stablecoin depeg detected (±0.5%)
"""

import logging
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

logger = logging.getLogger("trigger")


class TriggerDetector:
    """Checks latest market data against trigger thresholds."""

    def __init__(
        self,
        oi_change_threshold: float = 8.0,
        liq_volume_threshold: float = 50_000_000,
        depeg_threshold: float = 0.5,
    ):
        self.oi_change_threshold = oi_change_threshold
        self.liq_volume_threshold = liq_volume_threshold
        self.depeg_threshold = depeg_threshold

    def check(self, snapshot) -> list[str]:
        """
        Check a MarketSnapshot for trigger conditions.

        Returns:
            List of trigger reasons (empty = no trigger)
        """
        triggers = []

        # OI rapid change
        if snapshot.oi_change_4h_pct is not None:
            if abs(snapshot.oi_change_4h_pct) > self.oi_change_threshold:
                direction = "buildup" if snapshot.oi_change_4h_pct > 0 else "unwind"
                triggers.append(
                    f"OI_RAPID_{direction.upper()}: "
                    f"{snapshot.oi_change_4h_pct:+.1f}% (threshold ±{self.oi_change_threshold}%)"
                )

        # Large liquidation volume
        if snapshot.forced_liquidations_1h is not None:
            if snapshot.forced_liquidations_1h > self.liq_volume_threshold:
                triggers.append(
                    f"LIQUIDATION_SPIKE: "
                    f"${snapshot.forced_liquidations_1h/1e6:.1f}M in 1h "
                    f"(threshold ${self.liq_volume_threshold/1e6:.0f}M)"
                )

        # Stablecoin depeg
        if snapshot.stablecoin_depeg:
            triggers.append(
                f"STABLECOIN_DEPEG: {snapshot.depeg_details or 'detected'}"
            )

        if triggers:
            logger.warning(f"TRIGGERS FIRED: {triggers}")

        return triggers

    def check_from_db(self) -> list[str]:
        """Check the latest snapshot from storage."""
        try:
            from data_collector.storage import SnapshotStorage
            storage = SnapshotStorage(
                db_path=os.path.join(ROOT_DIR, "data", "market_snapshots.db")
            )
            snapshot = storage.get_latest()
            if not snapshot:
                return []
            return self.check(snapshot)
        except Exception as e:
            logger.error(f"Trigger check failed: {e}")
            return []
