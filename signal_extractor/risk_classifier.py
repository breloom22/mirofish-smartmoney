"""
Risk Classifier
Classifies Risk Level [1-5] from Direction Score and Cascade Probability.

Risk Level matrix (Design Doc Section 6.1):

| Level | Condition                                        | Meaning       |
|-------|--------------------------------------------------|---------------|
| 1     | Cascade < 0.2, |Direction| < 0.3                | Calm          |
| 2     | Cascade < 0.3, |Direction| 0.3~0.5              | Slight bias   |
| 3     | Cascade 0.3~0.5 OR |Direction| > 0.5            | Caution       |
| 4     | Cascade 0.5~0.7 AND |Direction| > 0.5           | Danger        |
| 5     | Cascade > 0.7                                    | Cascade imminent |

Thresholds are loaded from config/settings.yaml (risk_levels section).
"""

import logging
import os

import yaml

logger = logging.getLogger(__name__)

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SETTINGS_PATH = os.path.join(_ROOT_DIR, "config", "settings.yaml")

# Default thresholds (used if settings.yaml fails to load)
_DEFAULT_CASCADE_THRESHOLDS = [0.2, 0.3, 0.5, 0.7]
_DEFAULT_DIRECTION_THRESHOLDS = [0.3, 0.5]

_cached_thresholds = None


def _load_thresholds() -> tuple[list[float], list[float]]:
    """Load risk thresholds from settings.yaml with caching."""
    global _cached_thresholds
    if _cached_thresholds is not None:
        return _cached_thresholds

    try:
        with open(_SETTINGS_PATH, "r", encoding="utf-8") as f:
            settings = yaml.safe_load(f)
        risk = settings.get("risk_levels", {})
        cascade_t = risk.get("cascade_thresholds", _DEFAULT_CASCADE_THRESHOLDS)
        direction_t = risk.get("direction_thresholds", _DEFAULT_DIRECTION_THRESHOLDS)
        _cached_thresholds = (cascade_t, direction_t)
        return _cached_thresholds
    except Exception as e:
        logger.warning(f"Failed to load risk thresholds from settings.yaml: {e}")
        _cached_thresholds = (_DEFAULT_CASCADE_THRESHOLDS, _DEFAULT_DIRECTION_THRESHOLDS)
        return _cached_thresholds


def classify_risk(direction_score: float, cascade_probability: float) -> int:
    """
    Classify risk level from direction score and cascade probability.

    Thresholds loaded from config/settings.yaml:
      cascade_thresholds: [L1_max, L2_max, L4_min, L5_min]  (default: [0.2, 0.3, 0.5, 0.7])
      direction_thresholds: [low, high]                       (default: [0.3, 0.5])

    Args:
        direction_score: [-1.0, 1.0]
        cascade_probability: [0.0, 1.0]

    Returns:
        Risk level 1-5
    """
    cascade_t, direction_t = _load_thresholds()
    ct1, ct2, ct3, ct4 = cascade_t[0], cascade_t[1], cascade_t[2], cascade_t[3]
    dt_low, dt_high = direction_t[0], direction_t[1]

    abs_dir = abs(direction_score)

    # Level 5: Cascade imminent
    if cascade_probability > ct4:
        return 5

    # Level 4: Danger
    if cascade_probability >= ct3 and abs_dir > dt_high:
        return 4

    # Level 3: Caution
    if cascade_probability >= ct2 or abs_dir > dt_high:
        return 3

    # Level 2: Slight bias
    if cascade_probability < ct2 and dt_low <= abs_dir <= dt_high:
        return 2

    # Level 1: Calm
    return 1


def risk_label(level: int) -> str:
    """Human-readable label for risk level."""
    labels = {
        1: "Calm — no signal, normal operations",
        2: "Slight bias — monitor, use Direction as reference",
        3: "Caution — consider position reduction",
        4: "Danger — halt new entries",
        5: "Cascade imminent — close positions, defensive mode",
    }
    return labels.get(level, "Unknown")
