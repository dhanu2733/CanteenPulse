"""Administrator dashboard aggregation.

Everything here is computed from the database on each request; the dashboard
renders what this returns rather than any fixed sample numbers.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.utils import ensure_utc, iso, utcnow
from app.models import Canteen, FoodPreparation, FoodWaste, MealSale, QueueObservation, ServiceRecord
from app.services import data_service, demand_service, queue_service


def _next_meal(now_local: datetime) -> tuple[date, str]:
    hour = now_local.hour
    if hour < 11:
        return now_local.date(), "breakfast"
    if hour < 15:
        return now_local.date(), "lunch"
    if hour < 18:
        return now_local.date(), "snack"
    if hour < 21:
        return now_local.date(), "dinner"
    return now_local.date() + timedelta(days=1), "breakfast"


def _local_date(value: datetime | None) -> date | None:
    aware = ensure_utc(value)
    return aware.astimezone().date() if aware else None


def summary(db: Session, canteen_id: int = 1, include_demo: bool = True) -> dict[str, Any]:
    canteen = db.get(Canteen, canteen_id)
    now_local = datetime.now().astimezone()
    today = now_local.date()

    status = queue_service.current_status(db, canteen_id, include_demo=include_demo)

    observations = list(db.scalars(select(QueueObservation).where(QueueObservation.canteen_id == canteen_id)))
    services = list(db.scalars(select(ServiceRecord).where(ServiceRecord.canteen_id == canteen_id)))
    sales = list(db.scalars(select(MealSale).where(MealSale.canteen_id == canteen_id)))
    preparations = list(db.scalars(select(FoodPreparation).where(FoodPreparation.canteen_id == canteen_id)))
    wastes = list(db.scalars(select(FoodWaste).where(FoodWaste.canteen_id == canteen_id)))

    def _keep(row) -> bool:
        return include_demo or not row.is_demo

    observations = [row for row in observations if _keep(row)]
    services = [row for row in services if _keep(row)]
    sales = [row for row in sales if _keep(row)]
    preparations = [row for row in preparations if _keep(row)]
    wastes = [row for row in wastes if _keep(row)]

    today_observations = [row for row in observations if _local_date(row.observed_at) == today]
    today_services = [row for row in services if _local_date(row.arrived_at) == today]
    today_sales = [row for row in sales if row.date == today]
    today_preparations = [row for row in preparations if row.date == today]
    today_wastes = [row for row in wastes if row.date == today]

    waits_minutes = []
    for row in today_services:
        arrived, started = ensure_utc(row.arrived_at), ensure_utc(row.service_start_at)
        if arrived and started:
            waits_minutes.append((started - arrived).total_seconds() / 60.0)

    prepared_today = sum(row.quantity_prepared for row in today_preparations)
    discarded_today = sum(row.quantity_discarded for row in today_wastes)
    leftover_today = sum(row.quantity_leftover for row in today_wastes)
    portions_today = sum(row.quantity_sold for row in today_sales)
    revenue_today = sum(
        float(row.quantity_sold) * float(row.unit_price) for row in today_sales if row.unit_price is not None
    )

    target_date, period = _next_meal(now_local)
    forecast = demand_service.predict_demand(
        db,
        canteen_id=canteen_id,
        target_date=target_date,
        meal_period=period,
        include_demo=include_demo,
        record_history=False,
    )

    alerts: list[dict[str, str]] = []
    age = status.get("age_minutes")
    if status.get("observation") is None:
        alerts.append({"level": "warning", "message": "No queue observation recorded yet — students see no live estimate."})
    elif age is not None and age > 45:
        alerts.append(
            {"level": "warning", "message": f"Last queue observation was {age:.0f} minutes ago; the student app flags it as stale."}
        )

    waste_pct_today = (100.0 * discarded_today / prepared_today) if prepared_today else None
    if waste_pct_today is not None and waste_pct_today > 10:
        alerts.append(
            {"level": "warning", "message": f"{waste_pct_today:.1f}% of today's prepared food was discarded."}
        )

    stockout_items = sorted(
        {
            row.food_item_id
            for row in sales
            if row.date >= today - timedelta(days=7)
            and any(
                prep.food_item_id == row.food_item_id
                and prep.date == row.date
                and prep.meal_period == row.meal_period
                and prep.quantity_prepared <= row.quantity_sold
                for prep in preparations
            )
        }
    )
    if stockout_items:
        alerts.append(
            {"level": "info", "message": f"{len(stockout_items)} item(s) sold out in the last 7 days; demand may be under-served."}
        )

    wait_status = queue_service.ml_service.wait_model_status(db)
    if wait_status["is_fallback"]:
        alerts.append(
            {
                "level": "info",
                "message": (
                    f"Queue predictions use the baseline formula ({wait_status['labelled_observations_available']}"
                    f"/{settings.MIN_TRAINING_SAMPLES} labelled observations collected)."
                ),
            }
        )

    counts = data_service.demo_counts(db)

    return {
        "generated_at": iso(utcnow()),
        "canteen": {
            "id": canteen.id if canteen else canteen_id,
            "name": canteen.name if canteen else f"Canteen {canteen_id}",
            "location": canteen.location if canteen else None,
            "opening_time": canteen.opening_time if canteen else None,
            "closing_time": canteen.closing_time if canteen else None,
        },
        "queue": {
            "queue_length": (status.get("observation") or {}).get("queue_length"),
            "observed_at": (status.get("observation") or {}).get("observed_at"),
            "is_stale": status.get("is_stale"),
            "age_minutes": age,
            "crowd_level": status.get("crowd_level"),
            "predicted_wait_minutes": (status.get("prediction") or {}).get("estimated_remaining_wait_minutes"),
            "model": {
                "name": (status.get("prediction") or {}).get("model_name"),
                "version": (status.get("prediction") or {}).get("model_version"),
                "is_fallback": (status.get("prediction") or {}).get("is_fallback"),
            },
            "recommended_visit": status.get("recommended_visit"),
        },
        "today": {
            "date": today.isoformat(),
            "observations": len(today_observations),
            "avg_wait_minutes": round(sum(waits_minutes) / len(waits_minutes), 2) if waits_minutes else None,
            "service_records": len(today_services),
            "prepared_portions": prepared_today,
            "sales_portions": portions_today,
            "sales_revenue": round(revenue_today, 2),
            "leftover_portions": leftover_today,
            "discarded_portions": discarded_today,
            "waste_pct": None if waste_pct_today is None else round(waste_pct_today, 2),
        },
        "next_meal": {
            "meal_period": period,
            "date": target_date.isoformat(),
            "predicted_portions": forecast["total_predicted_portions"],
            "is_fallback": forecast["is_fallback"],
            "model_version": forecast["model_version"],
            "items": forecast["items"],
        },
        "alerts": alerts,
        "data_source": {
            "include_demo": include_demo,
            "demo_rows": counts["demo_rows"],
            "real_rows": counts["real_rows"],
            "tables": counts["tables"],
        },
    }
