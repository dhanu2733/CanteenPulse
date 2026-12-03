"""Generate the model-evaluation report (documentation deliverable).

This script trains the models on the currently stored data, then writes metrics
that were actually measured on a chronological test split. If a model does not
beat its baseline it says so.

Run::

    python -m data_science.evaluation.report
    python -m data_science.evaluation.report --real-only
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import pandas as pd

from data_science.common import (
    PROJECT_ROOT,
    REPORTS_DIR,
    ensure_directories,
    markdown_table,
    population_label,
)

from app.database.session import SessionLocal  # noqa: E402
from app.services import demand_service, ml_service  # noqa: E402


def _metrics_table(models: dict[str, Any], unit: str) -> str:
    rows = []
    for name, metrics in models.items():
        rows.append(
            {
                "model": name,
                "n_test": metrics.get("n"),
                f"MAE ({unit})": metrics.get("mae_seconds", metrics.get("mae_portions")),
                f"RMSE ({unit})": metrics.get("rmse_seconds", metrics.get("rmse_portions")),
                "R²": metrics.get("r2"),
            }
        )
    return markdown_table(pd.DataFrame(rows))


def build_report(include_demo: bool = True) -> Path:
    ensure_directories()
    db = SessionLocal()
    try:
        wait_training = ml_service.train_wait_model(db, include_demo=include_demo)
        demand_training = demand_service.train_demand_models(db, include_demo=include_demo)
        evaluation = ml_service.evaluation_report(db, include_demo=include_demo)
        status = ml_service.wait_model_status(db)
        demand_artifact = demand_service.load_demand_artifact()
    finally:
        db.close()

    crowd = evaluation["crowd_classification"]
    patterns = evaluation["operating_patterns"]

    wait_section: list[str]
    if wait_training.get("models"):
        wait_section = [
            f"- Training samples: **{wait_training['n_samples']}** "
            f"(train {wait_training['n_train']}, test {wait_training['n_test']}); "
            f"required minimum {wait_training['required_samples']}.",
            f"- Split: {wait_training['split']}.",
            "",
            _metrics_table(wait_training["models"], "seconds"),
            "",
            f"- Selected model: **{wait_training.get('selected_model') or 'baseline fallback'}**",
            f"- Beat baseline: **{wait_training.get('beat_baseline')}** · serving version: "
            f"`{wait_training.get('model_version')}`",
            f"- {wait_training.get('message', '')}",
        ]
    else:
        wait_section = [
            f"- Status: **{wait_training['status']}**",
            f"- Labeled observations: **{wait_training['n_samples']}** of "
            f"{wait_training['required_samples']} required.",
            f"- {wait_training.get('message', '')}",
        ]

    if crowd.get("status") == "ok":
        crowd_rows = markdown_table(
            pd.DataFrame(
                [
                {
                    "classifier": name,
                    "accuracy": metrics["accuracy"],
                    "precision_macro": metrics["precision_macro"],
                    "recall_macro": metrics["recall_macro"],
                    "f1_macro": metrics["f1_macro"],
                }
                    for name, metrics in crowd["models"].items()
                ]
            )
        )
        crowd_section = [
            f"- Samples: **{crowd['n_samples']}**; class counts: {crowd['class_counts']}.",
            f"- Label provenance: {crowd['label_provenance']}",
            "",
            crowd_rows,
            "",
            f"- Note: {crowd['circularity_note']}",
        ]
    else:
        crowd_section = [f"- Status: **{crowd.get('status')}** — {crowd.get('message', '')}"]

    if patterns.get("status") == "ok":
        pattern_rows = markdown_table(
            pd.DataFrame(
                [
                    {
                        "cluster": cluster["label"],
                        "profiles": cluster["n_profiles"],
                        "mean_queue": cluster["mean_queue_length"],
                        "mean_wait_min": cluster["mean_wait_minutes"],
                        "hours": ",".join(str(h) for h in cluster["hours"][:6]),
                    }
                    for cluster in patterns["clusters"]
                ]
            )
        )
        pattern_section = [
            f"- Algorithm: {patterns['algorithm']}; k = {patterns['n_clusters']}; "
            f"silhouette = {patterns['silhouette_score']}.",
            "",
            pattern_rows,
        ]
    else:
        pattern_section = [f"- Status: **{patterns.get('status')}** — {patterns.get('message', '')}"]

    demand_rows = []
    for series in demand_training["series"]:
        metrics = (series.get("metrics") or {}).get(
            series.get("selected_model") or "historical_mean_baseline", {}
        )
        demand_rows.append(
            {
                "item": series["food_item_id"],
                "meal_period": series["meal_period"],
                "status": series["status"],
                "series_rows": series["n_rows"],
                "MAE (portions)": metrics.get("mae_portions"),
                "R²": metrics.get("r2"),
            }
        )
    demand_table = markdown_table(pd.DataFrame(demand_rows)) if demand_rows else "_No series evaluated._"

    lines = [
        "# Machine Learning Model Report",
        "",
        f"Population: **{population_label(include_demo)}** · generated from the live database.",
        "",
        "Produced by `data_science/evaluation/report.py`; numbers are measured on a",
        "chronological hold-out split, never on training data.",
        "",
        "## 1. Queue remaining-wait regression",
        "",
        "Target: `queue_observations.remaining_wait_seconds` (a forward wait measured for that",
        "snapshot). Features: queue length, active counters, available staff, recent average",
        "service time, order complexity factor, meal-period index, weekday, hour of day.",
        "",
        *wait_section,
        "",
        "### Serving state",
        "",
        f"- Active model: `{status['model_name']}` version `{status['model_version']}` "
        f"(fallback: {status['is_fallback']}).",
        f"- Labelled observations available: {status['labelled_observations_available']}.",
        f"- Fallback method: {status['fallback_method']}.",
        "",
        "## 2. Crowd-level classification",
        "",
        *crowd_section,
        "",
        "## 3. Operating-pattern clustering (K-means)",
        "",
        *pattern_section,
        "",
        "## 4. Meal-demand forecasting",
        "",
        f"- Model version: `{(demand_artifact or {}).get('version', demand_service.FALLBACK_VERSION)}`; "
        f"series trained: **{demand_training['n_series_trained']}** of {demand_training['n_series_evaluated']}.",
        "- One model per (food item, meal period); features are lag-1, lag-2, 3-day and 7-day",
        "  rolling means plus weekday/weekend flags.",
        "",
        demand_table,
        "",
        "Stock-out days are counted separately (`stockout_days_last_14`) because recorded sales",
        "understate true demand when an item runs out.",
        "",
        "## 5. Rules that were followed",
        "",
        "- Chronological train/test split for every time-dependent model.",
        "- Preprocessing (scalers) fitted inside the pipeline on training rows only.",
        "- A historical-mean baseline is always evaluated; a model is promoted only if it beats",
        "  the baseline on the held-out test set.",
        "- Artefacts store model version, training timestamp and metrics.",
        "- Fallback is explicit (`is_fallback=true`), never disguised as a trained prediction.",
        "",
        "## 6. Limitations",
        "",
        "- Demo rows are synthetic. Metrics on demo data validate the pipeline, not the canteen.",
        "- The dataset is small; test windows contain few observations and intervals are wide.",
        "- Meal period and weekday enter as ordinal indices, which linear models approximate.",
        "- Crowd labels are derived from measured waits, so classifier scores measure rule",
        "  reproduction rather than an independent human crowd judgement.",
        "- Retrain after collecting at least a few weeks of real records.",
        "",
        "## 7. Reproduce",
        "",
        "```bash",
        "python scripts/train_models.py",
        "python -m data_science.evaluation.report",
        "```",
        "",
    ]
    text = "\n".join(lines)

    report_path = REPORTS_DIR / "ml_model_report.md"
    report_path.write_text(text, encoding="utf-8")
    doc_path = PROJECT_ROOT / "documentation" / "ml_model_report.md"
    doc_path.parent.mkdir(parents=True, exist_ok=True)
    doc_path.write_text(text, encoding="utf-8")
    return report_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the CanteenPulse ML model report")
    parser.add_argument("--real-only", action="store_true")
    args = parser.parse_args()
    path = build_report(include_demo=not args.real_only)
    print(f"Report written to {path}")
    print(f"Copy written to {PROJECT_ROOT / 'documentation' / 'ml_model_report.md'}")


if __name__ == "__main__":
    main()
