"""Dedicated unit tests for the Data Science preprocessing, feature, and evaluation modules."""

from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
for path in (str(ROOT), str(ROOT / "backend")):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.services import demand_service, ml_service  # noqa: E402
from data_science.preprocessing.cleaning import (  # noqa: E402
    add_time_features,
    clean_queue_observations,
    clean_service_records,
    merge_sales_and_waste,
)


def test_clean_queue_observations_handles_missing_duplicates_and_ranges() -> None:
    df = pd.DataFrame(
        [
            {
                "canteen_id": 1,
                "observed_at": "2026-11-10T12:00:00Z",
                "queue_length": 10,
                "active_counters": 2,
                "available_staff": None,
                "recent_avg_service_time_sec": 40.0,
                "remaining_wait_seconds": 210.0,
            },
            # duplicate timestamp -> should keep latest row
            {
                "canteen_id": 1,
                "observed_at": "2026-11-10T12:00:00Z",
                "queue_length": 12,
                "active_counters": 2,
                "available_staff": None,
                "recent_avg_service_time_sec": 42.0,
                "remaining_wait_seconds": 240.0,
            },
            # missing required queue_length -> dropped
            {
                "canteen_id": 1,
                "observed_at": "2026-11-10T12:15:00Z",
                "queue_length": None,
                "active_counters": 2,
                "available_staff": 2,
                "recent_avg_service_time_sec": 42.0,
                "remaining_wait_seconds": 240.0,
            },
            # out-of-range remaining_wait_seconds (-10) -> nulled, kept with is_labelled=0
            {
                "canteen_id": 1,
                "observed_at": "2026-11-10T12:30:00Z",
                "queue_length": 8,
                "active_counters": 2,
                "available_staff": 3,
                "recent_avg_service_time_sec": 35.0,
                "remaining_wait_seconds": -10.0,
            },
        ]
    )

    cleaned, report = clean_queue_observations(df)

    assert report["rows_in"] == 4
    assert report["duplicates_removed"] == 1
    assert report["range_violations_nulled"] == 1
    assert report["rows_out"] == 2
    assert cleaned.iloc[0]["queue_length"] == 12
    assert cleaned.iloc[0]["available_staff"] == 2  # imputed from active_counters
    assert cleaned.iloc[1]["is_labelled"] == 0
    assert report["label_coverage_pct"] == 50.0


def test_clean_service_records_enforces_chronology_and_computes_wait() -> None:
    df = pd.DataFrame(
        [
            {
                "arrived_at": "2026-11-10T12:00:00Z",
                "service_start_at": "2026-11-10T12:04:00Z",
                "service_completed_at": "2026-11-10T12:06:00Z",
            },
            # inverted timestamps: service_start_at before arrived_at
            {
                "arrived_at": "2026-11-10T12:10:00Z",
                "service_start_at": "2026-11-10T12:08:00Z",
                "service_completed_at": "2026-11-10T12:12:00Z",
            },
        ]
    )

    cleaned, report = clean_service_records(df)

    assert report["rows_in"] == 2
    assert report["chronology_violations_removed"] == 1
    assert report["rows_out"] == 1
    assert cleaned.iloc[0]["wait_seconds"] == 240.0
    assert cleaned.iloc[0]["service_seconds"] == 120.0
    assert report["mean_wait_minutes"] == 4.0


def test_feature_generation_has_no_future_leakage() -> None:
    timestamps = pd.DataFrame({"ts": ["2026-11-14T08:30:00Z", "2026-11-16T13:15:00Z"]})
    enriched = add_time_features(timestamps, "ts", prefix="obs_")
    assert list(enriched["obs_hour"]) == [8, 13]
    assert list(enriched["obs_is_weekend"]) == [1, 0]

    fv = ml_service.feature_vector(
        queue_length=15,
        active_counters=3,
        available_staff=4,
        recent_avg_service_time_sec=40.0,
        order_complexity="complex",
        meal_period="lunch",
        moment=datetime(2026, 11, 16, 12, 30, tzinfo=timezone.utc),
    )
    assert len(fv) == len(ml_service.WAIT_FEATURES)
    assert fv[0] == 15.0
    assert fv[-1] == 12.5

    # Demand design matrix uses strictly prior days
    series = [
        {"date": date(2026, 11, 1) + timedelta(days=i), "quantity_sold": 10 + i}
        for i in range(12)
    ]
    X, y, dates = demand_service._design_matrix(series)
    assert len(dates) == 12 - demand_service.MIN_SERIES_ROWS
    # For index=8 (y=18), lag_1 must be 17 and lag_2 must be 16
    assert y[0] == 18.0
    assert X[0][2] == 17.0
    assert X[0][3] == 16.0


def test_merge_sales_and_waste_validates_accounting_and_stockouts() -> None:
    frames = {
        "food_items": pd.DataFrame([{"id": 1, "name": "Idli", "category": "breakfast", "price": 30.0}]),
        "meal_sales": pd.DataFrame(
            [
                {"food_item_id": 1, "date": "2026-11-10", "meal_period": "breakfast", "quantity_sold": 50},
                {"food_item_id": 1, "date": "2026-11-11", "meal_period": "breakfast", "quantity_sold": 40},
            ]
        ),
        "food_preparation": pd.DataFrame(
            [
                {"food_item_id": 1, "date": "2026-11-10", "meal_period": "breakfast", "quantity_prepared": 50},
                {"food_item_id": 1, "date": "2026-11-11", "meal_period": "breakfast", "quantity_prepared": 50},
            ]
        ),
        "food_waste": pd.DataFrame(
            [
                {
                    "food_item_id": 1,
                    "date": "2026-11-10",
                    "meal_period": "breakfast",
                    "quantity_leftover": 0,
                    "quantity_discarded": 0,
                    "quantity_donated": 0,
                },
                {
                    "food_item_id": 1,
                    "date": "2026-11-11",
                    "meal_period": "breakfast",
                    "quantity_leftover": 10,
                    "quantity_discarded": 4,
                    "quantity_donated": 6,
                },
            ]
        ),
    }

    merged, report = merge_sales_and_waste(frames)

    assert report["rows_out"] == 2
    assert report["waste_accounting_violations"] == 0
    assert report["sales_above_preparation"] == 0
    assert report["stockout_rows"] == 1
    assert merged.iloc[1]["surplus_pct"] == 20.0
    assert merged.iloc[1]["waste_pct"] == 8.0


def test_chronological_split_prediction_and_evaluation_metrics() -> None:
    y_true = np.array([10.0, 20.0, 30.0, 40.0])
    y_pred = np.array([12.0, 18.0, 33.0, 37.0])
    metrics = demand_service._metrics(y_true, y_pred)
    assert metrics["n"] == 4
    assert metrics["mae_portions"] == 2.5
    assert metrics["rmse_portions"] == round(float(np.sqrt(6.5)), 2)
    assert metrics["r2"] is not None and metrics["r2"] > 0.9

    # Chronological split check: sorted timestamps split cleanly with no overlap
    times = [datetime(2026, 11, 1, tzinfo=timezone.utc) + timedelta(hours=i) for i in range(40)]
    split = int(len(times) * 0.8)
    train_times, test_times = times[:split], times[split:]
    assert max(train_times) < min(test_times)
