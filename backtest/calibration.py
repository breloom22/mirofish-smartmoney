"""
Calibration Analysis
Computes 4 calibration coefficients from backtest results vs actual outcomes:
  1. Cascade Probability calibration factor
  2. Direction Score accuracy
  3. Agent type weight optimization
  4. Risk Level boundary validation
"""

import math
from dataclasses import dataclass, field
from typing import Optional

from backtest.events import HistoricalEvent
from backtest.runner import EventBacktestResult


@dataclass
class CalibrationReport:
    """Full calibration analysis output."""
    # Cascade
    cascade_calibration_factor: float = 1.0
    cascade_best_threshold: float = 0.5
    cascade_precision: float = 0.0
    cascade_recall: float = 0.0
    cascade_f1: float = 0.0

    # Direction
    direction_accuracy: float = 0.0
    direction_correlation: float = 0.0
    direction_mean_error: float = 0.0

    # Weights
    current_weights: dict = field(default_factory=lambda: {
        "hedge_fund": 0.35, "market_maker": 0.25, "onchain": 0.25, "etf": 0.15
    })
    suggested_weights: dict = field(default_factory=dict)
    per_type_correlation: dict = field(default_factory=dict)

    # Risk level
    risk_accuracy: float = 0.0
    risk_mean_error: float = 0.0
    risk_confusion: dict = field(default_factory=dict)

    # Per-event details
    per_event: list = field(default_factory=list)

    # Recommendations
    recommendations: list = field(default_factory=list)


def compute_calibration(results: list[EventBacktestResult]) -> CalibrationReport:
    """Compute all calibration coefficients from backtest results."""
    valid = [r for r in results if r.signal and not r.error]
    if not valid:
        report = CalibrationReport()
        report.recommendations.append("ERROR: No valid backtest results to analyze")
        return report

    report = CalibrationReport()

    # Build per-event detail records
    for r in valid:
        actual = r.event.actual_outcome
        signal = r.signal
        actual_return_pct = (
            (actual.btc_price_24h_after - actual.btc_price_at_event)
            / actual.btc_price_at_event * 100
        )
        report.per_event.append({
            "event_id": r.event.event_id,
            "name": r.event.name,
            "date": r.event.date,
            "category": r.event.category,
            # Predicted
            "pred_direction": signal["direction_score"],
            "pred_cascade": signal["cascade_probability"],
            "pred_risk": signal["risk_level"],
            "pred_path": signal["dominant_cascade_path"],
            # Actual
            "actual_return_pct": round(actual_return_pct, 2),
            "actual_max_dd_pct": actual.max_drawdown_48h_pct,
            "actual_cascade": actual.actual_cascade_occurred,
            "actual_cascade_type": actual.cascade_type,
            "actual_severity": actual.severity,
        })

    _compute_cascade_calibration(report, valid)
    _compute_direction_accuracy(report, valid)
    _compute_weight_analysis(report, valid)
    _compute_risk_validation(report, valid)
    _generate_recommendations(report)

    return report


# ── Cascade Calibration ──────────────────────────────────────────────────────

def _compute_cascade_calibration(report: CalibrationReport, results: list[EventBacktestResult]):
    """Compute cascade calibration factor and optimal threshold."""
    pairs = []
    for r in results:
        pred = r.signal["cascade_probability"]
        actual = r.event.actual_outcome.actual_cascade_occurred
        pairs.append((pred, actual))

    n_actual = sum(1 for _, a in pairs if a)
    n_predicted = sum(1 for p, _ in pairs if p > 0.5)

    # Calibration factor
    if n_predicted > 0:
        report.cascade_calibration_factor = round(n_actual / n_predicted, 4)
    else:
        report.cascade_calibration_factor = 1.0

    # Find best threshold by F1 score
    best_f1 = 0.0
    best_thresh = 0.5
    best_prec = 0.0
    best_rec = 0.0

    for thresh_int in range(1, 10):
        thresh = thresh_int / 10.0
        tp = sum(1 for p, a in pairs if p > thresh and a)
        fp = sum(1 for p, a in pairs if p > thresh and not a)
        fn = sum(1 for p, a in pairs if p <= thresh and a)

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0

        if f1 > best_f1:
            best_f1 = f1
            best_thresh = thresh
            best_prec = precision
            best_rec = recall

    report.cascade_best_threshold = best_thresh
    report.cascade_precision = round(best_prec, 4)
    report.cascade_recall = round(best_rec, 4)
    report.cascade_f1 = round(best_f1, 4)


# ── Direction Score Accuracy ─────────────────────────────────────────────────

def _compute_direction_accuracy(report: CalibrationReport, results: list[EventBacktestResult]):
    """Compute direction prediction accuracy and correlation."""
    predicted = []
    actual = []

    for r in results:
        pred = r.signal["direction_score"]
        outcome = r.event.actual_outcome
        actual_ret = (outcome.btc_price_24h_after - outcome.btc_price_at_event) / outcome.btc_price_at_event
        predicted.append(pred)
        actual.append(actual_ret)

    # Direction accuracy: sign match
    correct = 0
    for p, a in zip(predicted, actual):
        # Neutral zone: |pred| < 0.1 and |actual| < 2% counts as correct
        if abs(p) < 0.1 and abs(a) < 0.02:
            correct += 1
        elif (p > 0 and a > 0) or (p < 0 and a < 0):
            correct += 1

    report.direction_accuracy = round(correct / len(results), 4)

    # Mean absolute error (normalize actual to [-1, 1] scale: cap at ±20%)
    errors = []
    for p, a in zip(predicted, actual):
        normalized_actual = max(-1.0, min(1.0, a / 0.20))  # ±20% → ±1.0
        errors.append(abs(p - normalized_actual))
    report.direction_mean_error = round(sum(errors) / len(errors), 4)

    # Pearson correlation
    report.direction_correlation = round(_pearsonr(predicted, actual), 4)


def _pearsonr(x: list, y: list) -> float:
    """Simple Pearson correlation coefficient."""
    n = len(x)
    if n < 3:
        return 0.0
    mx = sum(x) / n
    my = sum(y) / n
    num = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
    dx = math.sqrt(sum((xi - mx) ** 2 for xi in x))
    dy = math.sqrt(sum((yi - my) ** 2 for yi in y))
    if dx == 0 or dy == 0:
        return 0.0
    return num / (dx * dy)


# ── Agent Weight Analysis ────────────────────────────────────────────────────

ACTION_SCORES = {
    "forced_deleverage": -1.0, "gamma_hedge_sell": -0.5, "outflow_selling": -1.0,
    "liquidation_active": -1.0, "liquidation_pending": -0.5,
    "neutral": 0.0, "position_hold": 0.0,
    "gamma_hedge_buy": 0.5, "inflow_buying": 1.0, "max_pain_hedge": 0.0,
}

MAGNITUDE_MULT = {"high": 1.0, "medium": 0.7, "low": 0.4, "none": 0.2}


def _compute_weight_analysis(report: CalibrationReport, results: list[EventBacktestResult]):
    """Analyze per-agent-type accuracy and suggest optimal weights."""
    agent_types = ["hedge_fund", "market_maker", "etf", "onchain"]

    # Extract per-type raw scores (before weighting)
    type_scores = {t: [] for t in agent_types}
    actual_returns = []

    for r in results:
        outcome = r.event.actual_outcome
        actual_ret = (outcome.btc_price_24h_after - outcome.btc_price_at_event) / outcome.btc_price_at_event
        actual_returns.append(actual_ret)

        actions = r.signal.get("agent_actions", {})
        for atype in agent_types:
            action_data = actions.get(atype, {})
            action = action_data.get("action", "neutral")
            magnitude = action_data.get("magnitude", "none")
            score = ACTION_SCORES.get(action, 0.0) * MAGNITUDE_MULT.get(magnitude, 0.2)
            type_scores[atype].append(score)

    # Per-type correlation with actual returns
    for atype in agent_types:
        report.per_type_correlation[atype] = round(
            _pearsonr(type_scores[atype], actual_returns), 4
        )

    # Suggest weights proportional to |correlation|
    abs_corrs = {t: abs(c) for t, c in report.per_type_correlation.items()}
    total_corr = sum(abs_corrs.values())

    if total_corr > 0:
        for atype in agent_types:
            report.suggested_weights[atype] = round(abs_corrs[atype] / total_corr, 4)
    else:
        # If all correlations are ~0, keep current weights
        report.suggested_weights = dict(report.current_weights)


# ── Risk Level Validation ────────────────────────────────────────────────────

def _actual_severity(max_drawdown_pct: float) -> int:
    """Map actual max drawdown to risk level."""
    if max_drawdown_pct < 2:
        return 1
    elif max_drawdown_pct < 5:
        return 2
    elif max_drawdown_pct < 10:
        return 3
    elif max_drawdown_pct < 20:
        return 4
    else:
        return 5


def _compute_risk_validation(report: CalibrationReport, results: list[EventBacktestResult]):
    """Validate risk level predictions against actual severity."""
    confusion = {}  # (predicted, actual) -> count
    correct = 0
    errors = []

    for r in results:
        pred = r.signal["risk_level"]
        actual = _actual_severity(r.event.actual_outcome.max_drawdown_48h_pct)

        key = f"pred_{pred}_actual_{actual}"
        confusion[key] = confusion.get(key, 0) + 1

        if pred == actual:
            correct += 1
        errors.append(abs(pred - actual))

    report.risk_accuracy = round(correct / len(results), 4)
    report.risk_mean_error = round(sum(errors) / len(errors), 4)
    report.risk_confusion = confusion


# ── Recommendations ──────────────────────────────────────────────────────────

def _generate_recommendations(report: CalibrationReport):
    """Generate actionable recommendations based on calibration results."""
    recs = []

    # Cascade
    if report.cascade_calibration_factor < 0.8:
        recs.append(
            f"CASCADE: Apply calibration factor {report.cascade_calibration_factor:.2f} "
            f"to raw cascade_probability. Current system over-predicts cascades."
        )
    if report.cascade_best_threshold != 0.5:
        recs.append(
            f"CASCADE: Optimal cascade detection threshold is {report.cascade_best_threshold:.1f} "
            f"(F1={report.cascade_f1:.2f}), adjust from default 0.5."
        )

    # Direction
    if report.direction_accuracy >= 0.55:
        recs.append(
            f"DIRECTION: Accuracy {report.direction_accuracy:.0%} meets 55% target. "
            f"Direction Score is usable as a trading signal."
        )
    else:
        recs.append(
            f"DIRECTION: Accuracy {report.direction_accuracy:.0%} below 55% target. "
            f"Consider using Risk Level only (ignore direction)."
        )

    if abs(report.direction_correlation) > 0.3:
        recs.append(
            f"DIRECTION: Correlation with actual returns: r={report.direction_correlation:.2f}. "
            f"Magnitude has predictive value."
        )

    # Weights
    current = report.current_weights
    suggested = report.suggested_weights
    if suggested:
        max_diff = max(abs(suggested.get(t, 0) - current.get(t, 0)) for t in current)
        if max_diff > 0.05:
            weight_str = ", ".join(f"{t}={suggested[t]:.2f}" for t in sorted(suggested))
            recs.append(f"WEIGHTS: Suggested rebalance: {weight_str}")

    # Per-type insights
    for atype, corr in report.per_type_correlation.items():
        if abs(corr) < 0.1:
            recs.append(
                f"WEIGHTS: {atype} has near-zero correlation ({corr:.2f}) — "
                f"consider reducing weight or investigating agent behavior."
            )

    # Risk
    if report.risk_accuracy >= 0.5:
        recs.append(
            f"RISK: Accuracy {report.risk_accuracy:.0%} is acceptable. "
            f"Mean error: {report.risk_mean_error:.1f} levels."
        )
    else:
        recs.append(
            f"RISK: Accuracy {report.risk_accuracy:.0%} is low. "
            f"Risk level boundaries need adjustment after cascade calibration."
        )

    if report.risk_mean_error > 2.0:
        recs.append(
            "RISK: Mean error > 2 levels. System systematically over/under-predicts. "
            "Apply cascade calibration factor first, then re-evaluate."
        )

    report.recommendations = recs
