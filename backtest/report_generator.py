"""
Report Generator
Produces JSON and Markdown calibration reports from backtest results.
"""

import json
import os
from dataclasses import asdict
from datetime import datetime, timezone

from backtest.calibration import CalibrationReport
from backtest.runner import EventBacktestResult

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")


def generate_report(
    report: CalibrationReport,
    results: list[EventBacktestResult],
    output_dir: str = None,
):
    """Generate both JSON and Markdown calibration reports."""
    out = output_dir or OUTPUT_DIR
    os.makedirs(out, exist_ok=True)

    _write_json(report, out)
    _write_markdown(report, results, out)


def _write_json(report: CalibrationReport, output_dir: str):
    """Write machine-readable JSON report."""
    path = os.path.join(output_dir, "calibration_report.json")
    data = asdict(report)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"\nJSON report: {path}")


def _write_markdown(report: CalibrationReport, results: list[EventBacktestResult], output_dir: str):
    """Write human-readable Markdown report."""
    path = os.path.join(output_dir, "calibration_report.md")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines = []
    _l = lines.append

    _l(f"# MiroFish Smart Money Backtest Calibration Report")
    _l(f"Generated: {now}")
    _l(f"Events tested: {len(report.per_event)}")
    _l(f"Total simulation runs: {sum(len(r.db_paths) for r in results)}")
    _l("")

    # ── Summary ──
    _l("## Summary")
    _l("")
    _l(f"| Metric | Value |")
    _l(f"|--------|-------|")
    _l(f"| Cascade calibration factor | **{report.cascade_calibration_factor:.3f}** |")
    _l(f"| Cascade optimal threshold | {report.cascade_best_threshold:.1f} (F1={report.cascade_f1:.2f}) |")
    _l(f"| Direction accuracy | **{report.direction_accuracy:.0%}** (target: >55%) |")
    _l(f"| Direction correlation (r) | {report.direction_correlation:.3f} |")
    _l(f"| Risk level accuracy | **{report.risk_accuracy:.0%}** |")
    _l(f"| Risk mean error | {report.risk_mean_error:.1f} levels |")
    _l("")

    # ── Cascade ──
    _l("## Cascade Probability Calibration")
    _l("")
    _l(f"| Event | Date | Predicted | Actual | Correct? |")
    _l(f"|-------|------|-----------|--------|----------|")
    for e in report.per_event:
        pred = f"{e['pred_cascade']:.2f}"
        actual = "Yes" if e["actual_cascade"] else "No"
        correct = ""
        if e["pred_cascade"] > 0.5 and e["actual_cascade"]:
            correct = "TP"
        elif e["pred_cascade"] > 0.5 and not e["actual_cascade"]:
            correct = "FP"
        elif e["pred_cascade"] <= 0.5 and not e["actual_cascade"]:
            correct = "TN"
        else:
            correct = "FN"
        _l(f"| {e['name']} | {e['date']} | {pred} | {actual} | {correct} |")
    _l("")
    _l(f"**Calibration factor: {report.cascade_calibration_factor:.3f}** "
       f"(multiply raw cascade_probability by this)")
    _l(f"**Precision: {report.cascade_precision:.2f}, Recall: {report.cascade_recall:.2f}**")
    _l("")

    # ── Direction ──
    _l("## Direction Score Accuracy")
    _l("")
    _l(f"| Event | Date | Predicted | Actual 24h Return | Match? |")
    _l(f"|-------|------|-----------|-------------------|--------|")
    for e in report.per_event:
        pred = f"{e['pred_direction']:+.3f}"
        actual = f"{e['actual_return_pct']:+.1f}%"
        match = ""
        p, a = e["pred_direction"], e["actual_return_pct"]
        if abs(p) < 0.1 and abs(a) < 2:
            match = "Neutral"
        elif (p > 0 and a > 0) or (p < 0 and a < 0):
            match = "Yes"
        else:
            match = "**No**"
        _l(f"| {e['name']} | {e['date']} | {pred} | {actual} | {match} |")
    _l("")
    _l(f"**Accuracy: {report.direction_accuracy:.0%}** | "
       f"**Correlation: r={report.direction_correlation:.3f}** | "
       f"**Mean error: {report.direction_mean_error:.3f}**")
    _l("")

    # ── Weights ──
    _l("## Agent Type Weight Analysis")
    _l("")
    _l("| Type | Current Weight | Correlation with Actual | Suggested Weight |")
    _l("|------|---------------|------------------------|-----------------|")
    for atype in ["hedge_fund", "market_maker", "onchain", "etf"]:
        cur = report.current_weights.get(atype, 0)
        corr = report.per_type_correlation.get(atype, 0)
        sug = report.suggested_weights.get(atype, cur)
        diff = sug - cur
        diff_str = f"({diff:+.2f})" if abs(diff) > 0.02 else ""
        _l(f"| {atype} | {cur:.2f} | {corr:+.3f} | {sug:.2f} {diff_str} |")
    _l("")

    # ── Risk ──
    _l("## Risk Level Validation")
    _l("")
    _l("| Event | Date | Predicted Risk | Actual Severity | Error |")
    _l("|-------|------|---------------|----------------|-------|")
    for e in report.per_event:
        pred = e["pred_risk"]
        # Derive actual severity from max drawdown
        dd = e["actual_max_dd_pct"]
        if dd < 2:
            actual = 1
        elif dd < 5:
            actual = 2
        elif dd < 10:
            actual = 3
        elif dd < 20:
            actual = 4
        else:
            actual = 5
        err = pred - actual
        err_str = f"{err:+d}" if err != 0 else "0"
        _l(f"| {e['name']} | {e['date']} | {pred} | {actual} | {err_str} |")
    _l("")
    _l(f"**Accuracy: {report.risk_accuracy:.0%}** | "
       f"**Mean error: {report.risk_mean_error:.1f} levels**")
    _l("")

    # ── Recommendations ──
    _l("## Recommendations")
    _l("")
    for i, rec in enumerate(report.recommendations, 1):
        _l(f"{i}. {rec}")
    _l("")

    # ── Per-event detail ──
    _l("## Per-Event Signal Details")
    _l("")
    for e in report.per_event:
        _l(f"### {e['name']} ({e['date']})")
        _l(f"- Category: {e['category']}")
        _l(f"- **Predicted**: direction={e['pred_direction']:+.3f}, "
           f"cascade={e['pred_cascade']:.2f}, risk={e['pred_risk']}, "
           f"path={e['pred_path']}")
        _l(f"- **Actual**: 24h return={e['actual_return_pct']:+.1f}%, "
           f"max DD={e['actual_max_dd_pct']:.1f}%, "
           f"cascade={'Yes' if e['actual_cascade'] else 'No'} "
           f"({e['actual_cascade_type']}), severity={e['actual_severity']}")
        _l("")

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"Markdown report: {path}")
