"""Write a statistical report from the same service the API exposes.

Run::

    python -m data_science.statistics.report
    python -m data_science.statistics.report --real-only

Nothing is simulated: every number comes from the records currently stored in
the database.
"""

from __future__ import annotations

import argparse
from typing import Any

import pandas as pd

from data_science.common import REPORTS_DIR, ensure_directories, markdown_table, population_label

from app.database.session import SessionLocal  # noqa: E402
from app.services import statistics_service  # noqa: E402


def _format_stats_table(variables: dict[str, Any]) -> str:
    rows = []
    for name, payload in variables.items():
        stats = payload["stats"]
        rows.append(
            {
                "variable": name,
                "unit": payload["unit"],
                "n": stats.get("n"),
                "mean": stats.get("mean"),
                "median": stats.get("median"),
                "mode": stats.get("mode"),
                "std_dev": stats.get("std_dev"),
                "variance": stats.get("variance"),
                "min": stats.get("min"),
                "max": stats.get("max"),
                "q1": stats.get("q1"),
                "q3": stats.get("q3"),
                "outliers_iqr": stats.get("outlier_count_iqr"),
            }
        )
    return markdown_table(pd.DataFrame(rows))


def _correlation_table(correlation: dict[str, Any]) -> str:
    if not correlation.get("matrix"):
        return f"Not enough data: {correlation.get('note', '')}"
    frame = pd.DataFrame(correlation["matrix"]).round(3)
    frame.insert(0, "variable", frame.index)
    return markdown_table(frame)


def build_report(include_demo: bool = True) -> Path:
    ensure_directories()
    db = SessionLocal()
    try:
        descriptive = statistics_service.descriptive_report(db, include_demo=include_demo)
        correlation = statistics_service.correlation_report(db, include_demo=include_demo)
        inference = statistics_service.inference_report(db, include_demo=include_demo)
        by_period = statistics_service.meal_period_breakdown(db, include_demo=include_demo)
    finally:
        db.close()

    period_table = markdown_table(pd.DataFrame(by_period))

    if inference.get("status") == "ok":
        inference_block = [
            f"- **H0**: {inference['h0']}",
            f"- **H1**: {inference['h1']}",
            f"- **Design**: {inference['design']['groups']}; {inference['design']['test']}",
            f"- **Sample sizes**: before = {inference['sample_size']['before']}, after = {inference['sample_size']['after']}",
            f"- **Point estimate**: mean difference = {inference['point_estimate']['mean_difference_minutes']} minutes "
            f"({inference['point_estimate']['direction']}, {inference['point_estimate']['pct_change']}% vs before)",
            f"- **95% CI for the difference**: "
            f"[{inference['confidence_interval_95']['low_minutes']}, "
            f"{inference['confidence_interval_95']['high_minutes']}] minutes",
            f"- **Test statistic**: t = {inference['test']['statistic']}, p = {inference['test']['p_value']}",
            f"- **Robustness**: {inference['robustness']['name']} p = {inference['robustness']['p_value']}",
            f"- **Interpretation**: {inference['interpretation']}",
            "- **Limitations**:",
            *[f"  - {item}" for item in inference["limitations"]],
        ]
    else:
        inference_block = [
            f"Status: **{inference['status']}**",
            "",
            inference.get("message", ""),
            "",
            f"- **H0**: {inference['h0']}",
            f"- **H1**: {inference['h1']}",
            f"- Sample sizes: before = {inference['sample_size']['before']}, after = {inference['sample_size']['after']}",
        ]

    lines = [
        "# Statistical Report",
        "",
        f"Population: **{population_label(include_demo)}** · generated "
        f"{descriptive['generated_at']}",
        "",
        "Source: `backend/app/services/statistics_service.py`, also exposed at",
        "`GET /api/v1/analytics/descriptive`, `/correlation` and `/inference`.",
        "",
        "## 1. Descriptive statistics",
        "",
        _format_stats_table(descriptive["variables"]),
        "",
        "Definitions: variance and standard deviation use the sample (n−1) denominator;",
        "the mode is the most frequent value; outliers use the 1.5 × IQR fence.",
        "",
        "## 2. Waiting time by meal period",
        "",
        period_table,
        "",
        "## 3. Correlation analysis",
        "",
        _correlation_table(correlation),
        "",
        f"Interpretation: {correlation.get('highlights', {}).get('interpretation', 'n/a')}",
        "",
        f"Caveat: {correlation.get('highlights', {}).get('caveat', 'n/a')}",
        "",
        "## 4. Statistical inference (before vs after)",
        "",
        *inference_block,
        "",
        "## 5. Method notes",
        "",
        "- Confidence interval for a mean uses the t distribution with n−1 degrees of freedom.",
        "- The before/after test is Welch's independent two-sample t-test because the groups are",
        "  independent customers recorded in different periods, not the same person measured twice.",
        "- Mann–Whitney U is reported as a distribution-free robustness check.",
        "- A significant p-value indicates an association in this sample; it does not by itself prove",
        "  that the operational change caused the difference.",
        "",
    ]
    path = REPORTS_DIR / "statistical_report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the CanteenPulse statistical report")
    parser.add_argument("--real-only", action="store_true")
    args = parser.parse_args()
    path = build_report(include_demo=not args.real_only)
    print(f"Report written to {path}")


if __name__ == "__main__":
    main()
