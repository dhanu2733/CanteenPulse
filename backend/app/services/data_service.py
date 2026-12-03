"""CSV import/export, data-quality reporting and demo-data management."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import numpy as np
from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.utils import ensure_utc, iso, utcnow
from app.models import (
    FoodPreparation,
    FoodWaste,
    MealSale,
    QueueObservation,
    ServiceRecord,
    User,
)
from app.schemas.meals import PreparationCreate, SaleCreate, WasteCreate
from app.schemas.queue import ObservationCreate, ServiceRecordCreate
from app.services import audit_service

CSV_HEADERS: dict[str, list[str]] = {
    "queue_observations": [
        "canteen_id",
        "observed_at",
        "queue_length",
        "active_counters",
        "available_staff",
        "recent_avg_service_time_sec",
        "order_complexity",
        "meal_period",
        "remaining_wait_minutes",
        "source",
        "notes",
    ],
    "service_records": [
        "canteen_id",
        "arrived_at",
        "service_start_at",
        "service_completed_at",
        "order_size",
        "meal_period",
        "counter_id",
        "operational_phase",
    ],
    "food_preparation": [
        "canteen_id",
        "food_item_id",
        "date",
        "meal_period",
        "quantity_prepared",
    ],
    "meal_sales": ["canteen_id", "food_item_id", "date", "meal_period", "quantity_sold", "unit_price"],
    "food_waste": [
        "canteen_id",
        "food_item_id",
        "date",
        "meal_period",
        "quantity_leftover",
        "quantity_discarded",
        "quantity_donated",
    ],
}

REQUIRED_HEADERS: dict[str, list[str]] = {
    "queue_observations": [
        "observed_at",
        "queue_length",
        "active_counters",
        "available_staff",
        "recent_avg_service_time_sec",
        "meal_period",
    ],
    "service_records": ["arrived_at", "service_start_at", "service_completed_at", "meal_period"],
    "food_preparation": ["food_item_id", "date", "meal_period", "quantity_prepared"],
    "meal_sales": ["food_item_id", "date", "meal_period", "quantity_sold"],
    "food_waste": ["food_item_id", "date", "meal_period", "quantity_leftover", "quantity_discarded"],
}

_DATETIME_KINDS = {"queue_observations", "service_records"}


def _blank_to_none(row: dict[str, str]) -> dict[str, str | None]:
    return {key: (value.strip() if isinstance(value, str) and value.strip() != "" else None) for key, value in row.items()}


def _upsert(db: Session, model, key_filters: dict, values: dict, is_demo: bool):
    existing = db.scalar(select(model).filter_by(**key_filters))
    if existing is None:
        record = model(**{**key_filters, **values, "is_demo": is_demo})
        db.add(record)
        return record, True
    for field, value in values.items():
        setattr(existing, field, value)
    return existing, False


def import_csv(
    db: Session,
    *,
    kind: str,
    content: bytes,
    dry_run: bool = False,
    is_demo: bool = False,
    user: User | None = None,
) -> dict[str, Any]:
    """Validate and load a CSV file. Row-level errors never abort the whole import."""
    if kind not in CSV_HEADERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown dataset '{kind}'. Valid values: {', '.join(CSV_HEADERS)}",
        )
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="CSV must be UTF-8 encoded"
        ) from exc

    reader = csv.DictReader(io.StringIO(text))
    headers = [name.strip() for name in (reader.fieldnames or [])]
    missing = [name for name in REQUIRED_HEADERS[kind] if name not in headers]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"CSV is missing required column(s): {', '.join(missing)}",
        )

    inserted = updated = 0
    errors: list[dict[str, Any]] = []
    for index, raw in enumerate(reader, start=2):  # row 1 is the header
        cleaned = _blank_to_none({(key or "").strip(): value for key, value in raw.items() if key})
        # blank optional cells fall back to schema defaults instead of failing validation
        row = {key: value for key, value in cleaned.items() if value is not None}
        try:
            if kind == "queue_observations":
                payload = ObservationCreate.model_validate(
                    {
                        **row,
                        "remaining_wait_minutes": row.get("remaining_wait_minutes"),
                    }
                )
                observed_at = payload.resolved_observed_at()
                values = {
                    "canteen_id": payload.canteen_id,
                    "observed_at": observed_at,
                    "queue_length": payload.queue_length,
                    "active_counters": payload.active_counters,
                    "available_staff": payload.available_staff,
                    "recent_avg_service_time_sec": payload.recent_avg_service_time_sec,
                    "order_complexity": payload.order_complexity,
                    "meal_period": payload.meal_period,
                    "remaining_wait_seconds": (
                        int(round(payload.remaining_wait_minutes * 60))
                        if payload.remaining_wait_minutes is not None
                        else None
                    ),
                    "source": "import",
                    "notes": payload.notes,
                }
                key = {"canteen_id": payload.canteen_id, "observed_at": observed_at}
                record, created = _upsert(db, QueueObservation, key, values, is_demo)
            elif kind == "service_records":
                payload = ServiceRecordCreate.model_validate(row)
                values = {
                    "canteen_id": payload.canteen_id,
                    "arrived_at": payload.arrived_at,
                    "service_start_at": payload.service_start_at,
                    "service_completed_at": payload.service_completed_at,
                    "order_size": payload.order_size,
                    "meal_period": payload.meal_period,
                    "counter_id": payload.counter_id,
                    "operational_phase": payload.operational_phase,
                }
                key = {"canteen_id": payload.canteen_id, "arrived_at": payload.arrived_at}
                record, created = _upsert(db, ServiceRecord, key, values, is_demo)
            elif kind == "food_preparation":
                payload = PreparationCreate.model_validate(row)
                key = {
                    "canteen_id": payload.canteen_id,
                    "food_item_id": payload.food_item_id,
                    "date": payload.date,
                    "meal_period": payload.meal_period,
                }
                record, created = _upsert(db, FoodPreparation, key, {"quantity_prepared": payload.quantity_prepared}, is_demo)
            elif kind == "meal_sales":
                payload = SaleCreate.model_validate(row)
                key = {
                    "canteen_id": payload.canteen_id,
                    "food_item_id": payload.food_item_id,
                    "date": payload.date,
                    "meal_period": payload.meal_period,
                }
                record, created = _upsert(
                    db,
                    MealSale,
                    key,
                    {"quantity_sold": payload.quantity_sold, "unit_price": payload.unit_price},
                    is_demo,
                )
            else:  # food_waste
                payload = WasteCreate.model_validate(row)
                key = {
                    "canteen_id": payload.canteen_id,
                    "food_item_id": payload.food_item_id,
                    "date": payload.date,
                    "meal_period": payload.meal_period,
                }
                record, created = _upsert(
                    db,
                    FoodWaste,
                    key,
                    {
                        "quantity_leftover": payload.quantity_leftover,
                        "quantity_discarded": payload.quantity_discarded,
                        "quantity_donated": payload.quantity_donated,
                    },
                    is_demo,
                )
            if created:
                inserted += 1
            else:
                updated += 1
        except ValidationError as exc:
            errors.append({"row": index, "error": exc.errors()[0].get("msg", "invalid row")})
        except HTTPException as exc:
            errors.append({"row": index, "error": str(exc.detail)})
        except Exception as exc:  # pragma: no cover - defensive
            errors.append({"row": index, "error": f"{type(exc).__name__}: {exc}"})

    if dry_run:
        db.rollback()
    else:
        db.commit()
        audit_service.log(
            db,
            action="data.import",
            user=user,
            entity=kind,
            details={"inserted": inserted, "updated": updated, "errors": len(errors), "is_demo": is_demo},
        )

    return {
        "kind": kind,
        "dry_run": dry_run,
        "is_demo": is_demo,
        "inserted": inserted,
        "updated": updated,
        "skipped": len(errors),
        "errors": errors[:20],
        "message": (
            "Validation only — nothing was written."
            if dry_run
            else f"{inserted} row(s) inserted, {updated} updated, {len(errors)} rejected."
        ),
    }


def export_csv(db: Session, kind: str, include_demo: bool = True) -> str:
    """Serialise a dataset to CSV text (UTF-8, header always present)."""
    if kind not in CSV_HEADERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown dataset '{kind}'. Valid values: {', '.join(CSV_HEADERS)}",
        )
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_HEADERS[kind], extrasaction="ignore")
    writer.writeheader()

    if kind == "queue_observations":
        stmt = select(QueueObservation).order_by(QueueObservation.observed_at)
        if not include_demo:
            stmt = stmt.where(QueueObservation.is_demo.is_(False))
        for row in db.scalars(stmt):
            writer.writerow(
                {
                    "canteen_id": row.canteen_id,
                    "observed_at": iso(row.observed_at),
                    "queue_length": row.queue_length,
                    "active_counters": row.active_counters,
                    "available_staff": row.available_staff,
                    "recent_avg_service_time_sec": row.recent_avg_service_time_sec,
                    "order_complexity": row.order_complexity,
                    "meal_period": row.meal_period,
                    "remaining_wait_minutes": (
                        round(row.remaining_wait_seconds / 60, 2) if row.remaining_wait_seconds is not None else ""
                    ),
                    "source": row.source,
                    "notes": row.notes or "",
                }
            )
    elif kind == "service_records":
        stmt = select(ServiceRecord).order_by(ServiceRecord.arrived_at)
        if not include_demo:
            stmt = stmt.where(ServiceRecord.is_demo.is_(False))
        for row in db.scalars(stmt):
            writer.writerow(
                {
                    "canteen_id": row.canteen_id,
                    "arrived_at": iso(row.arrived_at),
                    "service_start_at": iso(row.service_start_at),
                    "service_completed_at": iso(row.service_completed_at),
                    "order_size": row.order_size,
                    "meal_period": row.meal_period,
                    "counter_id": row.counter_id,
                    "operational_phase": row.operational_phase or "",
                }
            )
    elif kind == "food_preparation":
        stmt = select(FoodPreparation).order_by(FoodPreparation.date)
        if not include_demo:
            stmt = stmt.where(FoodPreparation.is_demo.is_(False))
        for row in db.scalars(stmt):
            writer.writerow(
                {
                    "canteen_id": row.canteen_id,
                    "food_item_id": row.food_item_id,
                    "date": row.date.isoformat(),
                    "meal_period": row.meal_period,
                    "quantity_prepared": row.quantity_prepared,
                }
            )
    elif kind == "meal_sales":
        stmt = select(MealSale).order_by(MealSale.date)
        if not include_demo:
            stmt = stmt.where(MealSale.is_demo.is_(False))
        for row in db.scalars(stmt):
            writer.writerow(
                {
                    "canteen_id": row.canteen_id,
                    "food_item_id": row.food_item_id,
                    "date": row.date.isoformat(),
                    "meal_period": row.meal_period,
                    "quantity_sold": row.quantity_sold,
                    "unit_price": float(row.unit_price) if row.unit_price is not None else "",
                }
            )
    else:
        stmt = select(FoodWaste).order_by(FoodWaste.date)
        if not include_demo:
            stmt = stmt.where(FoodWaste.is_demo.is_(False))
        for row in db.scalars(stmt):
            writer.writerow(
                {
                    "canteen_id": row.canteen_id,
                    "food_item_id": row.food_item_id,
                    "date": row.date.isoformat(),
                    "meal_period": row.meal_period,
                    "quantity_leftover": row.quantity_leftover,
                    "quantity_discarded": row.quantity_discarded,
                    "quantity_donated": row.quantity_donated,
                }
            )
    return buffer.getvalue()


def template_csv(kind: str) -> str:
    if kind not in CSV_HEADERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown dataset '{kind}'. Valid values: {', '.join(CSV_HEADERS)}",
        )
    buffer = io.StringIO()
    csv.writer(buffer).writerow(CSV_HEADERS[kind])
    return buffer.getvalue()


# --------------------------------------------------------------------------- #
# data quality
# --------------------------------------------------------------------------- #
def _outliers(values: list[float]) -> dict[str, Any]:
    arr = np.array([value for value in values if value is not None], dtype=float)
    if arr.size < 4:
        return {"n": int(arr.size), "count": 0, "note": "Too few values for an IQR outlier scan."}
    q1, q3 = np.percentile(arr, [25, 75])
    iqr = q3 - q1
    low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    count = int(((arr < low) | (arr > high)).sum())
    return {
        "n": int(arr.size),
        "q1": round(float(q1), 2),
        "q3": round(float(q3), 2),
        "lower_fence": round(float(low), 2),
        "upper_fence": round(float(high), 2),
        "count": count,
        "pct": round(100 * count / arr.size, 2),
    }


def quality_report(db: Session, include_demo: bool = True) -> dict[str, Any]:
    """Concrete data-quality checks over the operational tables."""
    obs_stmt = select(QueueObservation)
    svc_stmt = select(ServiceRecord)
    prep_stmt = select(FoodPreparation)
    sale_stmt = select(MealSale)
    waste_stmt = select(FoodWaste)
    if not include_demo:
        obs_stmt = obs_stmt.where(QueueObservation.is_demo.is_(False))
        svc_stmt = svc_stmt.where(ServiceRecord.is_demo.is_(False))
        prep_stmt = prep_stmt.where(FoodPreparation.is_demo.is_(False))
        sale_stmt = sale_stmt.where(MealSale.is_demo.is_(False))
        waste_stmt = waste_stmt.where(FoodWaste.is_demo.is_(False))

    observations = list(db.scalars(obs_stmt))
    services = list(db.scalars(svc_stmt))
    preparations = list(db.scalars(prep_stmt))
    sales = list(db.scalars(sale_stmt))
    wastes = list(db.scalars(waste_stmt))

    now = utcnow()
    future_obs = sum(1 for row in observations if (ensure_utc(row.observed_at) or now) > now + timedelta(minutes=5))
    duplicate_obs = len(observations) - len({(row.canteen_id, ensure_utc(row.observed_at)) for row in observations})
    labelled = sum(1 for row in observations if row.remaining_wait_seconds is not None)

    chronology_violations = sum(
        1
        for row in services
        if not (
            (ensure_utc(row.arrived_at) or now)
            <= (ensure_utc(row.service_start_at) or now)
            <= (ensure_utc(row.service_completed_at) or now)
        )
    )
    long_waits = sum(
        1
        for row in services
        if ((ensure_utc(row.service_start_at) or now) - (ensure_utc(row.arrived_at) or now)).total_seconds() > 7200
    )

    prep_map = {(row.food_item_id, row.date, row.meal_period): row.quantity_prepared for row in preparations}
    sold_over_prepared = 0
    over_accounted_prepared = 0
    remainder_violations = 0
    for sale in sales:
        prepared = prep_map.get((sale.food_item_id, sale.date, sale.meal_period))
        if prepared is not None and sale.quantity_sold > prepared:
            sold_over_prepared += 1
    waste_map = {(row.food_item_id, row.date, row.meal_period): row for row in wastes}
    for key, waste_row in waste_map.items():
        if waste_row.quantity_discarded + waste_row.quantity_donated > waste_row.quantity_leftover:
            remainder_violations += 1
        prepared = prep_map.get(key)
        sold = next(
            (
                sale.quantity_sold
                for sale in sales
                if (sale.food_item_id, sale.date, sale.meal_period) == key
            ),
            0,
        )
        if prepared is not None and sold + waste_row.quantity_leftover > prepared:
            # Distinct from sold > prepared: sold and leftover together overstate preparation.
            over_accounted_prepared += 1
    missing_waste_rows = len(
        set(prep_map) - set(waste_map)
    )

    datasets = {
        "queue_observations": {
            "rows": len(observations),
            "labelled_rows": labelled,
            "label_coverage_pct": round(100 * labelled / len(observations), 2) if observations else 0.0,
            "future_timestamps": future_obs,
            "duplicate_timestamps": duplicate_obs,
            "queue_length_outliers": _outliers([float(row.queue_length) for row in observations]),
            "service_time_outliers": _outliers([float(row.recent_avg_service_time_sec) for row in observations]),
        },
        "service_records": {
            "rows": len(services),
            "chronology_violations": chronology_violations,
            "waits_over_2h": long_waits,
            "wait_outliers": _outliers(
                [
                    ((ensure_utc(row.service_start_at) or now) - (ensure_utc(row.arrived_at) or now)).total_seconds()
                    / 60
                    for row in services
                ]
            ),
        },
        "food_preparation": {"rows": len(preparations)},
        "meal_sales": {
            "rows": len(sales),
            "sold_exceeds_prepared": sold_over_prepared,
            "sold_quantity_outliers": _outliers([float(row.quantity_sold) for row in sales]),
        },
        "food_waste": {
            "rows": len(wastes),
            "preparation_rows_without_waste_record": missing_waste_rows,
            "accounting_violations": remainder_violations,
            "sold_plus_leftover_exceeds_prepared": over_accounted_prepared,
            "discarded_outliers": _outliers([float(row.quantity_discarded) for row in wastes]),
        },
    }

    issues: list[str] = []
    if future_obs:
        issues.append(f"{future_obs} queue observation(s) are timestamped in the future.")
    if duplicate_obs:
        issues.append(f"{duplicate_obs} duplicate queue observation timestamp(s).")
    if chronology_violations:
        issues.append(f"{chronology_violations} service record(s) break arrival → start → completion ordering.")
    if sold_over_prepared:
        issues.append(f"{sold_over_prepared} sale/waste record(s) exceed the recorded preparation quantity.")
    if over_accounted_prepared:
        issues.append(
            f"{over_accounted_prepared} item/meal record(s) have sold + leftover greater than prepared."
        )
    if remainder_violations:
        issues.append(f"{remainder_violations} waste row(s) discard/donate more than the recorded leftover.")
    if missing_waste_rows:
        issues.append(f"{missing_waste_rows} preparation row(s) have no waste record yet.")
    if not observations:
        issues.append("No queue observations recorded — predictions use the fallback formula.")

    return {
        "generated_at": iso(now),
        "include_demo": include_demo,
        "population": "demo+real" if include_demo else "real only",
        "datasets": datasets,
        "issues": issues,
        "status": "ok" if not issues else "attention_needed",
        "checks_run": [
            "required-column presence and type validation on import",
            "timestamp chronology and future-timestamp scan",
            "duplicate key detection",
            "prepared/sold/leftover accounting",
            "IQR outlier scan per numeric column",
            "label coverage for the wait-time model",
        ],
    }


# --------------------------------------------------------------------------- #
# demo data bookkeeping
# --------------------------------------------------------------------------- #
_DEMO_MODELS: dict[str, Callable[[], Any]] = {
    "queue_observations": lambda: QueueObservation,
    "service_records": lambda: ServiceRecord,
    "food_preparation": lambda: FoodPreparation,
    "meal_sales": lambda: MealSale,
    "food_waste": lambda: FoodWaste,
}


def demo_counts(db: Session) -> dict[str, Any]:
    totals: dict[str, dict[str, int]] = {}
    demo_total = real_total = 0
    for name, factory in _DEMO_MODELS.items():
        model = factory()
        demo = len(list(db.scalars(select(model).where(model.is_demo.is_(True)))))
        real = len(list(db.scalars(select(model).where(model.is_demo.is_(False)))))
        totals[name] = {"demo": demo, "real": real}
        demo_total += demo
        real_total += real
    return {"tables": totals, "demo_rows": demo_total, "real_rows": real_total}


def delete_demo_data(db: Session, user: User | None = None) -> dict[str, Any]:
    deleted = {}
    for name, factory in _DEMO_MODELS.items():
        model = factory()
        rows = list(db.scalars(select(model).where(model.is_demo.is_(True))))
        for row in rows:
            db.delete(row)
        deleted[name] = len(rows)
    db.commit()
    audit_service.log(
        db, action="data.demo_deleted", user=user, entity="demo", details=deleted
    )
    return {"deleted": deleted, "message": "Only rows flagged is_demo=true were removed."}
