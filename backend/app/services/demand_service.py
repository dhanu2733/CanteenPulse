"""Meal-demand forecasting service.

One model per (food item, meal period) series. Features are built only from
strictly *earlier* days (lag-1, lag-2, rolling means), the split is
chronological, and each fitted model is compared with a historical-mean
baseline before it is allowed to serve predictions.

Stock-outs matter: when an item sells out, recorded sales underestimate demand.
The service reports ``stockout_days_last_14`` and never silently inflates the
forecast.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

import joblib
import numpy as np
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeRegressor
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import MEAL_PERIODS
from app.core.utils import iso, loads, local_today, utcnow
from app.models import FoodItem, FoodPreparation, FoodWaste, MealSale, PredictionHistory
from app.services import ml_service

DEMAND_FEATURES = [
    "day_of_week",
    "is_weekend",
    "lag_1",
    "lag_2",
    "rolling_mean_3",
    "rolling_mean_7",
]
MIN_SERIES_ROWS = 8  # rows needed before a lag/rolling feature vector can be built
FALLBACK_VERSION = "baseline-historical-mean-v1"


def _artifact_name() -> str:
    return "demand"


def load_demand_artifact() -> dict | None:
    path = ml_service._artifact_path(_artifact_name())
    if not path.exists():
        return None
    try:
        payload = joblib.load(path)
    except Exception:  # pragma: no cover - corrupted artefact
        return None
    return payload if isinstance(payload, dict) else None


# --------------------------------------------------------------------------- #
# data access
# --------------------------------------------------------------------------- #
def _series(
    db: Session, canteen_id: int, food_item_id: int, meal_period: str, include_demo: bool = True
) -> list[dict[str, Any]]:
    """Merged daily history for one item/meal-period, oldest first."""
    sales_stmt = select(MealSale).where(
        MealSale.canteen_id == canteen_id,
        MealSale.food_item_id == food_item_id,
        MealSale.meal_period == meal_period,
    )
    prep_stmt = select(FoodPreparation).where(
        FoodPreparation.canteen_id == canteen_id,
        FoodPreparation.food_item_id == food_item_id,
        FoodPreparation.meal_period == meal_period,
    )
    waste_stmt = select(FoodWaste).where(
        FoodWaste.canteen_id == canteen_id,
        FoodWaste.food_item_id == food_item_id,
        FoodWaste.meal_period == meal_period,
    )
    if not include_demo:
        sales_stmt = sales_stmt.where(MealSale.is_demo.is_(False))
        prep_stmt = prep_stmt.where(FoodPreparation.is_demo.is_(False))
        waste_stmt = waste_stmt.where(FoodWaste.is_demo.is_(False))

    sales = {row.date: row for row in db.scalars(sales_stmt)}
    prep = {row.date: row for row in db.scalars(prep_stmt)}
    waste = {row.date: row for row in db.scalars(waste_stmt)}

    days = sorted(set(sales) | set(prep))
    series = []
    for day in days:
        sold = sales[day].quantity_sold if day in sales else 0
        prepared = prep[day].quantity_prepared if day in prep else 0
        leftover = waste[day].quantity_leftover if day in waste else 0
        series.append(
            {
                "date": day,
                "quantity_sold": sold,
                "quantity_prepared": prepared,
                "quantity_leftover": leftover,
                "stockout": bool(prepared > 0 and leftover == 0 and sold >= prepared),
            }
        )
    return series


def _design_matrix(series: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray, list[date]]:
    """Build lag/rolling features from strictly earlier observations."""
    sold = [row["quantity_sold"] for row in series]
    X, y, dates = [], [], []
    for index in range(MIN_SERIES_ROWS, len(series)):
        history = sold[:index]
        target_date = series[index]["date"]
        dow = target_date.weekday()
        X.append(
            [
                float(dow),
                float(1 if dow >= 5 else 0),
                float(history[-1]),
                float(history[-2]),
                float(np.mean(history[-3:])),
                float(np.mean(history[-7:])),
            ]
        )
        y.append(float(sold[index]))
        dates.append(target_date)
    return np.array(X, dtype=float), np.array(y, dtype=float), dates


def _metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    n = int(y_true.size)
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    return {
        "n": n,
        "mae_portions": round(mae, 2),
        "rmse_portions": round(rmse, 2),
        "r2": round(float(r2_score(y_true, y_pred)), 4) if n > 1 else None,
    }


# --------------------------------------------------------------------------- #
# training
# --------------------------------------------------------------------------- #
def train_demand_models(db: Session, canteen_id: int = 1, include_demo: bool = True) -> dict[str, Any]:
    items = list(
        db.scalars(select(FoodItem).where(FoodItem.canteen_id == canteen_id, FoodItem.is_active.is_(True)))
    )
    series_models: dict[str, dict[str, Any]] = {}
    summary: list[dict[str, Any]] = []
    trained = 0

    for item in items:
        for period in MEAL_PERIODS:
            series = _series(db, canteen_id, item.id, period, include_demo)
            if len(series) < settings.MIN_TRAINING_SAMPLES:
                summary.append(
                    {
                        "food_item_id": item.id,
                        "food_item_name": item.name,
                        "meal_period": period,
                        "status": "insufficient_data",
                        "n_rows": len(series),
                        "required": settings.MIN_TRAINING_SAMPLES,
                    }
                )
                continue
            X, y, dates = _design_matrix(series)
            if X.shape[0] < 10:
                summary.append(
                    {
                        "food_item_id": item.id,
                        "food_item_name": item.name,
                        "meal_period": period,
                        "status": "insufficient_features",
                        "n_rows": int(X.shape[0]),
                        "required": 10,
                    }
                )
                continue

            split = min(max(int(len(y) * 0.8), 5), len(y) - 1)
            train_X, test_X = X[:split], X[split:]
            train_y, test_y = y[:split], y[split:]

            baseline_pred = np.full(test_y.shape, float(train_y.mean()))
            results: dict[str, Any] = {"historical_mean_baseline": _metrics(test_y, baseline_pred)}
            fitted: dict[str, Pipeline] = {}
            for name, estimator in {
                "linear_regression": LinearRegression(),
                "decision_tree_regressor": DecisionTreeRegressor(max_depth=5, min_samples_leaf=2, random_state=42),
            }.items():
                pipeline = Pipeline([("scaler", StandardScaler()), ("model", estimator)])
                pipeline.fit(train_X, train_y)
                results[name] = _metrics(test_y, pipeline.predict(test_X))
                fitted[name] = pipeline

            best = min(fitted, key=lambda key: results[key]["mae_portions"])
            promoted = results[best]["mae_portions"] < results["historical_mean_baseline"]["mae_portions"]
            key = f"{item.id}:{period}"
            if promoted:
                trained += 1
                series_models[key] = {
                    "food_item_id": item.id,
                    "meal_period": period,
                    "model_name": best,
                    "pipeline": fitted[best],
                    "metrics": results,
                    "n_train": int(train_y.size),
                    "n_test": int(test_y.size),
                    "residual_sd": results[best]["rmse_portions"],
                }
            summary.append(
                {
                    "food_item_id": item.id,
                    "food_item_name": item.name,
                    "meal_period": period,
                    "status": "trained" if promoted else "baseline_kept",
                    "selected_model": best if promoted else None,
                    "metrics": results,
                    "n_rows": len(series),
                }
            )

    version = utcnow().strftime("%Y%m%dT%H%M%SZ")
    payload = {
        "name": _artifact_name(),
        "version": version,
        "trained_at": iso(utcnow()),
        "include_demo": include_demo,
        "features": DEMAND_FEATURES,
        "series": series_models,
        "summary": summary,
    }
    ml_service.save_artifact(_artifact_name(), payload)

    return {
        "status": "trained" if trained else "baseline_only",
        "model_version": version,
        "n_series_trained": trained,
        "n_series_evaluated": len(summary),
        "trained_at": payload["trained_at"],
        "series": summary,
        "message": (
            f"{trained} item/period series beat their historical-mean baseline and will serve forecasts."
            if trained
            else "No series beat its baseline yet; forecasts use historical means and say so."
        ),
        "limitations": [
            "Sales understate demand on stock-out days; the stock-out count is reported alongside each forecast.",
            "Series with fewer than "
            f"{settings.MIN_TRAINING_SAMPLES} recorded days use the historical-mean baseline.",
            "Forecasts assume the menu and campus calendar stay similar to the observed period.",
        ],
    }


# --------------------------------------------------------------------------- #
# prediction
# --------------------------------------------------------------------------- #
def _baseline_forecast(series: list[dict[str, Any]], window: int = 14) -> float:
    recent = [row["quantity_sold"] for row in series[-window:]]
    if not recent:
        return 0.0
    return float(np.mean(recent))


def _next_features(series: list[dict[str, Any]], target: date) -> list[float] | None:
    sold = [row["quantity_sold"] for row in series]
    if len(sold) < 2:
        return None
    dow = target.weekday()
    recent7 = sold[-7:] if len(sold) >= 7 else sold
    return [
        float(dow),
        float(1 if dow >= 5 else 0),
        float(sold[-1]),
        float(sold[-2]),
        float(np.mean(sold[-3:])),
        float(np.mean(recent7)),
    ]


def predict_demand(
    db: Session,
    canteen_id: int = 1,
    target_date: date | None = None,
    meal_period: str = "lunch",
    include_demo: bool = True,
    persist_user_id: int | None = None,
    record_history: bool = True,
) -> dict[str, Any]:
    target = target_date or (local_today() + timedelta(days=1))
    artifact = load_demand_artifact()
    if artifact and artifact.get("include_demo") != include_demo:
        artifact = None  # population mismatch: never mix demo-trained models with real-only forecasts

    items = list(
        db.scalars(
            select(FoodItem)
            .where(FoodItem.canteen_id == canteen_id, FoodItem.is_active.is_(True))
            .order_by(FoodItem.name)
        )
    )
    if not items:
        return {
            "canteen_id": canteen_id,
            "date": target,
            "meal_period": meal_period,
            "items": [],
            "total_predicted_portions": 0,
            "model_version": FALLBACK_VERSION,
            "is_fallback": True,
            "note": "No active food items exist for this canteen yet.",
        }

    forecasts: list[dict[str, Any]] = []
    for item in items:
        series = _series(db, canteen_id, item.id, meal_period, include_demo)
        cutoff = target - timedelta(days=14)
        recent_stockouts = sum(1 for row in series if row["date"] >= cutoff and row["stockout"])
        baseline = _baseline_forecast(series)
        entry: dict[str, Any] = {
            "food_item_id": item.id,
            "food_item_name": item.name,
            "stockout_days_last_14": int(recent_stockouts),
        }

        model_entry = (artifact or {}).get("series", {}).get(f"{item.id}:{meal_period}")
        vector = _next_features(series, target)
        if model_entry is not None and vector is not None:
            predicted = float(model_entry["pipeline"].predict(np.array([vector], dtype=float))[0])
            predicted = max(predicted, 0.0)
            spread = float(model_entry.get("residual_sd") or max(predicted * 0.2, 5.0))
            entry.update(
                {
                    "predicted_portions": int(round(predicted)),
                    "baseline_portions": int(round(baseline)),
                    "method": model_entry["model_name"],
                    "is_fallback": False,
                    "confidence_lower": int(max(round(predicted - 1.2816 * spread), 0)),
                    "confidence_upper": int(round(predicted + 1.2816 * spread)),
                }
            )
        else:
            entry.update(
                {
                    "predicted_portions": int(round(baseline)),
                    "baseline_portions": int(round(baseline)),
                    "method": "historical_mean_baseline",
                    "is_fallback": True,
                    "confidence_lower": int(max(round(baseline * 0.7), 0)),
                    "confidence_upper": int(round(baseline * 1.3)),
                }
            )
        # Advisory only: a small buffer for uncertainty, never applied automatically.
        entry["recommended_prepare"] = int(math.ceil(entry["predicted_portions"] * 1.05))
        forecasts.append(entry)

    total = sum(entry["predicted_portions"] for entry in forecasts)
    fallback = all(entry["is_fallback"] for entry in forecasts)
    payload = {
        "canteen_id": canteen_id,
        "date": target,
        "meal_period": meal_period,
        "items": forecasts,
        "total_predicted_portions": int(total),
        "model_version": (artifact or {}).get("version", FALLBACK_VERSION),
        "is_fallback": fallback,
        "note": (
            "Recommendations are advisory: nothing is changed automatically. Predicted portions for "
            "items flagged is_fallback come from a historical mean, not a trained model."
        ),
    }

    if record_history:
        db.add(
            PredictionHistory(
                canteen_id=canteen_id,
                prediction_type="demand",
                model_name="per_item_regression" if not fallback else FALLBACK_VERSION,
                model_version=payload["model_version"],
                input_payload=ml_service.dumps({"date": str(target), "meal_period": meal_period}),
                output_payload=ml_service.dumps(
                    {
                        "items": [
                            {"food_item_id": e["food_item_id"], "predicted_portions": e["predicted_portions"]}
                            for e in forecasts
                        ],
                        "total_predicted_portions": total,
                    }
                ),
                is_fallback=fallback,
                user_id=persist_user_id,
            )
        )
        db.commit()
    return payload


def demand_history(
    db: Session, canteen_id: int = 1, days: int = 14, include_demo: bool = True
) -> dict[str, Any]:
    """Actual sales/prepared/leftover per day plus stored forecasts for comparison."""
    since = local_today() - timedelta(days=days)
    sales_stmt = select(MealSale).where(MealSale.canteen_id == canteen_id, MealSale.date >= since)
    prep_stmt = select(FoodPreparation).where(FoodPreparation.canteen_id == canteen_id)
    waste_stmt = select(FoodWaste).where(FoodWaste.canteen_id == canteen_id)
    if not include_demo:
        sales_stmt = sales_stmt.where(MealSale.is_demo.is_(False))
        prep_stmt = prep_stmt.where(FoodPreparation.is_demo.is_(False))
        waste_stmt = waste_stmt.where(FoodWaste.is_demo.is_(False))
    sales = list(db.scalars(sales_stmt))
    preps = {
        (row.food_item_id, row.date, row.meal_period): row
        for row in db.scalars(prep_stmt)
    }
    waste = {
        (row.food_item_id, row.date, row.meal_period): row
        for row in db.scalars(waste_stmt)
    }
    names = {item.id: item.name for item in db.scalars(select(FoodItem).where(FoodItem.canteen_id == canteen_id))}

    rows = []
    daily: dict[date, dict[str, float]] = {}
    for sale in sales:
        key = (sale.food_item_id, sale.date, sale.meal_period)
        prepared = preps[key].quantity_prepared if key in preps else 0
        leftover = waste[key].quantity_leftover if key in waste else 0
        discarded = waste[key].quantity_discarded if key in waste else 0
        rows.append(
            {
                "date": sale.date,
                "meal_period": sale.meal_period,
                "food_item_id": sale.food_item_id,
                "food_item_name": names.get(sale.food_item_id, str(sale.food_item_id)),
                "quantity_sold": sale.quantity_sold,
                "quantity_prepared": prepared,
                "quantity_leftover": leftover,
                "quantity_discarded": discarded,
                "stockout": bool(prepared > 0 and leftover == 0 and sale.quantity_sold >= prepared),
            }
        )
        bucket = daily.setdefault(sale.date, {"sold": 0, "prepared": 0, "leftover": 0, "discarded": 0})
        bucket["sold"] += sale.quantity_sold
        bucket["prepared"] += prepared
        bucket["leftover"] += leftover
        bucket["discarded"] += discarded

    daily_rows = [
        {
            "date": day,
            "quantity_sold": int(values["sold"]),
            "quantity_prepared": int(values["prepared"]),
            "quantity_leftover": int(values["leftover"]),
            "quantity_discarded": int(values["discarded"]),
        }
        for day, values in sorted(daily.items())
    ]

    forecasts = []
    for history in db.scalars(
        select(PredictionHistory)
        .where(PredictionHistory.prediction_type == "demand")
        .order_by(PredictionHistory.created_at.desc())
        .limit(50)
    ):
        inputs = loads(history.input_payload) or {}
        outputs = loads(history.output_payload) or {}
        forecasts.append(
            {
                "created_at": iso(history.created_at),
                "date": inputs.get("date"),
                "meal_period": inputs.get("meal_period"),
                "model_version": history.model_version,
                "is_fallback": history.is_fallback,
                "items": outputs.get("items", []),
                "total_predicted_portions": outputs.get("total_predicted_portions"),
            }
        )

    return {
        "canteen_id": canteen_id,
        "days": days,
        "rows": sorted(rows, key=lambda r: (r["date"], r["meal_period"], r["food_item_name"])),
        "daily": daily_rows,
        "forecasts": forecasts,
        "definition": (
            "quantity_sold is what was rung up; stockout=true means the item ran out, so true demand "
            "may be higher than recorded sales."
        ),
    }
