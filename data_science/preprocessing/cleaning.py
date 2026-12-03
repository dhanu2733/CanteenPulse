"""Preprocessing pipeline for CanteenPulse operational data (DSA04 Unit II).

Every function is pure: it takes a DataFrame, returns a cleaned DataFrame and
never mutates the caller's data. ``run_pipeline`` produces a data-quality report
plus cleaned CSV snapshots under ``data_science/datasets/processed``.

Run::

    python -m data_science.preprocessing.cleaning
    python -m data_science.preprocessing.cleaning --real-only
"""

from __future__ import annotations

import argparse
from typing import Any

import numpy as np
import pandas as pd

from data_science.common import (
    PROCESSED_DIR,
    REPORTS_DIR,
    ensure_directories,
    load_frames,
    markdown_table,
    population_label,
)

QUEUE_RANGES = {
    "queue_length": (0, 500),
    "active_counters": (1, 20),
    "available_staff": (0, 50),
    "recent_avg_service_time_sec": (1, 900),
    "remaining_wait_seconds": (0, 10_800),
}


def _to_datetime(series: pd.Series) -> pd.Series:
    """Parse timestamps and normalise them to UTC (SQLite stores naive values)."""
    parsed = pd.to_datetime(series, errors="coerce", utc=True)
    return parsed


def _flag_outliers(series: pd.Series) -> pd.Series:
    """Boolean mask of IQR outliers (True = outlier)."""
    numeric = pd.to_numeric(series, errors="coerce")
    if numeric.notna().sum() < 4:
        return pd.Series(False, index=series.index)
    q1, q3 = numeric.quantile([0.25, 0.75])
    iqr = q3 - q1
    return (numeric < q1 - 1.5 * iqr) | (numeric > q3 + 1.5 * iqr)


def add_time_features(frame: pd.DataFrame, column: str, prefix: str = "") -> pd.DataFrame:
    """Add hour, weekday, weekend and business-period features."""
    out = frame.copy()
    stamps = _to_datetime(out[column])
    out[f"{prefix}timestamp"] = stamps
    out[f"{prefix}hour"] = stamps.dt.hour
    out[f"{prefix}day_of_week"] = stamps.dt.dayofweek
    out[f"{prefix}is_weekend"] = (stamps.dt.dayofweek >= 5).astype(int)
    out[f"{prefix}date"] = stamps.dt.date
    out[f"{prefix}month"] = stamps.dt.month
    return out


def clean_queue_observations(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean and enrich the queue-observation dataset (training source)."""
    report: dict[str, Any] = {"rows_in": int(len(frame))}
    if frame.empty:
        report.update({"rows_out": 0, "dropped": 0})
        return frame.copy(), report

    df = frame.copy()
    df["observed_at"] = _to_datetime(df["observed_at"])
    df = df.dropna(subset=["observed_at"])

    duplicates = int(df.duplicated(subset=["canteen_id", "observed_at"]).sum())
    df = df.drop_duplicates(subset=["canteen_id", "observed_at"], keep="last")

    range_violations = 0
    for column, (low, high) in QUEUE_RANGES.items():
        if column not in df.columns:
            continue
        numeric = pd.to_numeric(df[column], errors="coerce")
        invalid = numeric.notna() & ((numeric < low) | (numeric > high))
        range_violations += int(invalid.sum())
        df[column] = numeric.where(~invalid, np.nan)

    df = df.dropna(subset=["queue_length", "active_counters", "recent_avg_service_time_sec"])
    df["queue_length"] = df["queue_length"].astype(int)
    df["active_counters"] = df["active_counters"].astype(int)
    df["available_staff"] = df["available_staff"].fillna(df["active_counters"]).astype(int)

    df = add_time_features(df, "observed_at", prefix="observed_")
    df["hour_of_day"] = df["observed_hour"] + 0
    df["is_labelled"] = df["remaining_wait_seconds"].notna().astype(int)
    df["wait_outlier"] = _flag_outliers(df["remaining_wait_seconds"]).astype(int)
    df["queue_outlier"] = _flag_outliers(df["queue_length"]).astype(int)

    report.update(
        {
            "rows_out": int(len(df)),
            "duplicates_removed": duplicates,
            "range_violations_nulled": range_violations,
            "label_coverage_pct": round(100 * df["is_labelled"].mean(), 2) if len(df) else 0.0,
            "wait_outliers": int(df["wait_outlier"].sum()),
            "queue_outliers": int(df["queue_outlier"].sum()),
            "missing_values": {col: int(df[col].isna().sum()) for col in df.columns if df[col].isna().any()},
        }
    )
    return df, report


def clean_service_records(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean service records and derive historical total waiting time."""
    report: dict[str, Any] = {"rows_in": int(len(frame))}
    if frame.empty:
        report.update({"rows_out": 0})
        return frame.copy(), report

    df = frame.copy()
    for column in ("arrived_at", "service_start_at", "service_completed_at"):
        df[column] = _to_datetime(df[column])
    df = df.dropna(subset=["arrived_at", "service_start_at", "service_completed_at"])

    chronology = (df["arrived_at"] <= df["service_start_at"]) & (
        df["service_start_at"] <= df["service_completed_at"]
    )
    violations = int((~chronology).sum())
    df = df[chronology].copy()

    df["wait_seconds"] = (df["service_start_at"] - df["arrived_at"]).dt.total_seconds()
    df["service_seconds"] = (df["service_completed_at"] - df["service_start_at"]).dt.total_seconds()
    df = df[(df["wait_seconds"] >= 0) & (df["wait_seconds"] <= 14_400)]

    df["wait_minutes"] = df["wait_seconds"] / 60.0
    df["service_minutes"] = df["service_seconds"] / 60.0
    df = add_time_features(df, "arrived_at", prefix="arrived_")
    df["wait_outlier"] = _flag_outliers(df["wait_minutes"]).astype(int)

    report.update(
        {
            "rows_out": int(len(df)),
            "chronology_violations_removed": violations,
            "mean_wait_minutes": round(float(df["wait_minutes"].mean()), 3) if len(df) else None,
            "mean_service_minutes": round(float(df["service_minutes"].mean()), 3) if len(df) else None,
            "wait_outliers": int(df["wait_outlier"].sum()),
        }
    )
    return df, report


def merge_sales_and_waste(frames: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Join preparation, sales and waste into one per-item/meal record."""
    keys = ["food_item_id", "date", "meal_period"]
    sales = frames["meal_sales"].copy()
    prep = frames["food_preparation"].copy()
    waste = frames["food_waste"].copy()
    items = frames["food_items"][["id", "name", "category", "price"]].rename(columns={"id": "food_item_id"})

    if sales.empty and prep.empty:
        return pd.DataFrame(), {"rows_out": 0}

    merged = sales.merge(prep[keys + ["quantity_prepared"]], on=keys, how="outer")
    merged = merged.merge(
        waste[keys + ["quantity_leftover", "quantity_discarded", "quantity_donated"]], on=keys, how="outer"
    )
    merged = merged.merge(items, on="food_item_id", how="left")
    for column in ("quantity_sold", "quantity_prepared", "quantity_leftover", "quantity_discarded", "quantity_donated"):
        merged[column] = merged[column].fillna(0).astype(int)

    merged["date"] = pd.to_datetime(merged["date"]).dt.date
    merged["day_of_week"] = pd.to_datetime(merged["date"]).dt.dayofweek
    merged["is_weekend"] = (merged["day_of_week"] >= 5).astype(int)
    merged["waste_pct"] = np.where(
        merged["quantity_prepared"] > 0,
        100 * merged["quantity_discarded"] / merged["quantity_prepared"],
        np.nan,
    )
    merged["surplus_pct"] = np.where(
        merged["quantity_prepared"] > 0,
        100 * merged["quantity_leftover"] / merged["quantity_prepared"],
        np.nan,
    )
    merged["sell_through_pct"] = np.where(
        merged["quantity_prepared"] > 0,
        100 * merged["quantity_sold"] / merged["quantity_prepared"],
        np.nan,
    )
    merged["stockout"] = (
        (merged["quantity_prepared"] > 0)
        & (merged["quantity_leftover"] == 0)
        & (merged["quantity_sold"] >= merged["quantity_prepared"])
    )

    violations = int((merged["quantity_discarded"] + merged["quantity_donated"] > merged["quantity_leftover"]).sum())
    over_sold = int((merged["quantity_sold"] > merged["quantity_prepared"]).sum())
    report = {
        "rows_out": int(len(merged)),
        "waste_accounting_violations": violations,
        "sales_above_preparation": over_sold,
        "stockout_rows": int(merged["stockout"].sum()),
        "mean_waste_pct": round(float(merged["waste_pct"].mean()), 2) if merged["waste_pct"].notna().any() else None,
    }
    return merged, report


def quality_table(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per dataset with row count, duplicate count and missing values."""
    rows = []
    for name, frame in frames.items():
        rows.append(
            {
                "dataset": name,
                "rows": len(frame),
                "columns": len(frame.columns),
                "duplicate_rows": int(frame.duplicated().sum()) if len(frame) else 0,
                "columns_with_nulls": int(frame.isna().any().sum()) if len(frame) else 0,
                "total_nulls": int(frame.isna().sum().sum()) if len(frame) else 0,
            }
        )
    return pd.DataFrame(rows)


def run_pipeline(include_demo: bool = True) -> dict[str, Any]:
    ensure_directories()
    frames = load_frames(include_demo=include_demo)
    queue_clean, queue_report = clean_queue_observations(frames["queue_observations"])
    service_clean, service_report = clean_service_records(frames["service_records"])
    merged, merged_report = merge_sales_and_waste(frames)

    quality = quality_table({**frames, "merged_sales": merged})

    queue_clean.to_csv(PROCESSED_DIR / "queue_observations_clean.csv", index=False)
    service_clean.to_csv(PROCESSED_DIR / "service_records_clean.csv", index=False)
    merged.to_csv(PROCESSED_DIR / "sales_prepared_waste_merged.csv", index=False)

    lines = [
        "# Data Quality Report",
        "",
        f"Population: **{population_label(include_demo)}**",
        "",
        "Generated by `data_science/preprocessing/cleaning.py` "
        "(run: `python -m data_science.preprocessing.cleaning`).",
        "",
        "## Raw table overview",
        "",
        markdown_table(quality),
        "",
        "## Queue observations",
        "",
        *[f"- **{key}**: {value}" for key, value in queue_report.items()],
        "",
        "## Service records",
        "",
        *[f"- **{key}**: {value}" for key, value in service_report.items()],
        "",
        "## Sales / preparation / waste merge",
        "",
        *[f"- **{key}**: {value}" for key, value in merged_report.items()],
        "",
        "## How problems are handled",
        "",
        "- **Missing values**: numeric range violations are set to NaN, then rows missing the",
        "  features required for training are dropped (counts above).",
        "- **Duplicates**: queue observations are de-duplicated on `(canteen_id, observed_at)`.",
        "- **Timestamp validation**: service records must satisfy arrival ≤ service start ≤ completion.",
        "- **Outliers**: flagged with the 1.5 × IQR rule and kept (flagged, not silently deleted).",
        "- **Leftover vs waste**: leftovers are remaining food; only `quantity_discarded` is waste.",
        "",
        "Cleaned snapshots are written to `data_science/datasets/processed/`.",
        "",
    ]
    (REPORTS_DIR / "data_quality.md").write_text("\n".join(lines), encoding="utf-8")

    return {
        "population": population_label(include_demo),
        "queue": queue_report,
        "service": service_report,
        "merged": merged_report,
        "quality": quality,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the CanteenPulse preprocessing pipeline")
    parser.add_argument("--real-only", action="store_true", help="Exclude rows flagged is_demo")
    args = parser.parse_args()
    result = run_pipeline(include_demo=not args.real_only)
    print(f"Population: {result['population']}")
    print(result["quality"].to_string(index=False))
    print(f"\nQueue: {result['queue']}")
    print(f"Service: {result['service']}")
    print(f"Merged: {result['merged']}")
    print(f"\nReport: {REPORTS_DIR / 'data_quality.md'}")
    print(f"Cleaned snapshots: {PROCESSED_DIR}")


if __name__ == "__main__":
    main()
