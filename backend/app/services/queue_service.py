"""Queue domain logic: current status, history, statistics, best visiting windows."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import CROWD_LABEL_RULE, crowd_level_for_wait
from app.core.utils import ensure_utc, iso, utcnow
from app.models import Canteen, QueueObservation, ServiceRecord, User
from app.schemas.queue import ObservationCreate, ServiceRecordCreate
from app.services import audit_service, ml_service, statistics_service


def get_canteen(db: Session, canteen_id: int = 1) -> Canteen:
    canteen = db.get(Canteen, canteen_id)
    if canteen is None:
        from fastapi import HTTPException, status

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Canteen {canteen_id} does not exist"
        )
    return canteen


def latest_observation(
    db: Session, canteen_id: int = 1, include_demo: bool = True
) -> QueueObservation | None:
    stmt = (
        select(QueueObservation)
        .where(QueueObservation.canteen_id == canteen_id)
        .order_by(QueueObservation.observed_at.desc())
        .limit(1)
    )
    if not include_demo:
        stmt = stmt.where(QueueObservation.is_demo.is_(False))
    return db.scalars(stmt).first()


def observation_payload(row: QueueObservation) -> dict[str, Any]:
    observed = ensure_utc(row.observed_at)
    return {
        "id": row.id,
        "canteen_id": row.canteen_id,
        "observed_at": iso(observed),
        "queue_length": row.queue_length,
        "active_counters": row.active_counters,
        "available_staff": row.available_staff,
        "recent_avg_service_time_sec": row.recent_avg_service_time_sec,
        "order_complexity": row.order_complexity,
        "meal_period": row.meal_period,
        "remaining_wait_seconds": row.remaining_wait_seconds,
        "source": row.source,
        "notes": row.notes,
        "is_demo": row.is_demo,
    }


def _predict_from_observation(db: Session, row: QueueObservation) -> dict[str, Any]:
    return ml_service.predict_wait(
        db,
        queue_length=row.queue_length,
        active_counters=row.active_counters,
        available_staff=row.available_staff,
        recent_avg_service_time_sec=row.recent_avg_service_time_sec,
        order_complexity=row.order_complexity,
        meal_period=row.meal_period,
        at_time=ensure_utc(row.observed_at),
        canteen_id=row.canteen_id,
    )


def current_status(db: Session, canteen_id: int = 1, include_demo: bool = True) -> dict[str, Any]:
    """Latest recorded conditions + prediction + explicit freshness metadata."""
    row = latest_observation(db, canteen_id, include_demo=include_demo)
    now = utcnow()
    if row is None:
        return {
            "canteen_id": canteen_id,
            "observation": None,
            "prediction": None,
            "crowd_level": None,
            "label_rule": CROWD_LABEL_RULE,
            "is_stale": True,
            "age_minutes": None,
            "stale_after_minutes": settings.STALE_AFTER_MINUTES,
            "recommended_visit": None,
            "source_notice": (
                "No queue observation has been recorded yet. Data appears here only after a canteen "
                "supervisor submits conditions through the admin dashboard or API."
            ),
        }

    observed = ensure_utc(row.observed_at) or now
    age_minutes = round((now - observed).total_seconds() / 60.0, 1)
    prediction = _predict_from_observation(db, row)
    window = best_times(db, canteen_id, limit=1, include_demo=include_demo).get("windows") or []
    return {
        "canteen_id": canteen_id,
        "observation": observation_payload(row),
        "prediction": prediction,
        "crowd_level": prediction["crowd_level"],
        "label_rule": CROWD_LABEL_RULE,
        "is_stale": age_minutes > settings.STALE_AFTER_MINUTES,
        "age_minutes": age_minutes,
        "stale_after_minutes": settings.STALE_AFTER_MINUTES,
        "recommended_visit": window[0] if window else None,
        "source_notice": (
            "Queue conditions are entered manually by canteen staff unless the observation's "
            "'source' says otherwise. This is not an automated sensor feed."
        ),
    }


def create_observation(db: Session, payload: ObservationCreate, user: User | None = None) -> QueueObservation:
    get_canteen(db, payload.canteen_id)
    observed_at = payload.resolved_observed_at()
    row = QueueObservation(
        canteen_id=payload.canteen_id,
        observed_at=observed_at,
        queue_length=payload.queue_length,
        active_counters=payload.active_counters,
        available_staff=payload.available_staff,
        recent_avg_service_time_sec=payload.recent_avg_service_time_sec,
        order_complexity=payload.order_complexity,
        meal_period=payload.meal_period,
        remaining_wait_seconds=(
            int(round(payload.remaining_wait_minutes * 60)) if payload.remaining_wait_minutes is not None else None
        ),
        source=payload.source,
        notes=payload.notes,
        is_demo=False,
        created_by=user.id if user else None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    audit_service.log(
        db,
        action="queue.observation_created",
        user=user,
        entity="queue_observations",
        entity_id=row.id,
        details={
            "queue_length": row.queue_length,
            "active_counters": row.active_counters,
            "meal_period": row.meal_period,
            "source": row.source,
            "has_label": row.remaining_wait_seconds is not None,
        },
    )
    return row


def create_service_record(db: Session, payload: ServiceRecordCreate, user: User | None = None) -> ServiceRecord:
    get_canteen(db, payload.canteen_id)
    row = ServiceRecord(
        canteen_id=payload.canteen_id,
        arrived_at=payload.arrived_at,
        service_start_at=payload.service_start_at,
        service_completed_at=payload.service_completed_at,
        order_size=payload.order_size,
        meal_period=payload.meal_period,
        counter_id=payload.counter_id,
        operational_phase=payload.operational_phase,
        is_demo=False,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    audit_service.log(
        db,
        action="queue.service_record_created",
        user=user,
        entity="service_records",
        entity_id=row.id,
        details={"operational_phase": row.operational_phase, "meal_period": row.meal_period},
    )
    return row


def _rows_since(db: Session, canteen_id: int, days: int, model, include_demo: bool = True) -> list:
    since = utcnow() - timedelta(days=days)
    stmt = select(model).where(model.canteen_id == canteen_id)
    if model is ServiceRecord:
        stmt = stmt.where(ServiceRecord.arrived_at >= since)
    else:
        stmt = stmt.where(QueueObservation.observed_at >= since)
    if not include_demo:
        stmt = stmt.where(model.is_demo.is_(False))
    return list(db.scalars(stmt))


def history(
    db: Session, canteen_id: int = 1, days: int = 7, include_demo: bool = True
) -> dict[str, Any]:
    """Hourly and daily aggregates of recorded queue observations."""
    rows = _rows_since(db, canteen_id, days, QueueObservation, include_demo=include_demo)
    hourly: dict[tuple[str, int], list[QueueObservation]] = defaultdict(list)
    for row in rows:
        observed = ensure_utc(row.observed_at)
        if observed is None:
            continue
        hourly[(observed.date().isoformat(), observed.hour)].append(row)

    points = []
    for (day, hour), items in sorted(hourly.items()):
        waits = [row.remaining_wait_seconds / 60.0 for row in items if row.remaining_wait_seconds is not None]
        points.append(
            {
                "date": day,
                "hour": hour,
                "label": f"{day} {hour:02d}:00",
                "avg_queue_length": round(float(sum(r.queue_length for r in items)) / len(items), 2),
                "max_queue_length": max(r.queue_length for r in items),
                "avg_remaining_wait_minutes": round(float(sum(waits)) / len(waits), 2) if waits else None,
                "avg_counters": round(float(sum(r.active_counters for r in items)) / len(items), 2),
                "observations": len(items),
            }
        )

    daily: dict[str, list[QueueObservation]] = defaultdict(list)
    for row in rows:
        observed = ensure_utc(row.observed_at)
        if observed is not None:
            daily[observed.date().isoformat()].append(row)
    daily_points = [
        {
            "date": day,
            "observations": len(items),
            "avg_queue_length": round(float(sum(r.queue_length for r in items)) / len(items), 2),
            "max_queue_length": max(r.queue_length for r in items),
        }
        for day, items in sorted(daily.items())
    ]

    return {
        "canteen_id": canteen_id,
        "days": days,
        "include_demo": include_demo,
        "since": iso(utcnow() - timedelta(days=days)),
        "hourly": points,
        "daily": daily_points,
        "total_observations": len(rows),
        "note": (
            "Aggregates are computed from recorded observations only. Observed-at timestamps are "
            "stored in UTC and grouped by UTC hour."
        ),
    }


def stats(
    db: Session, canteen_id: int = 1, days: int = 30, include_demo: bool = True
) -> dict[str, Any]:
    rows = _rows_since(db, canteen_id, days, ServiceRecord, include_demo=include_demo)
    waits_minutes: list[float] = []
    services_minutes: list[float] = []
    for row in rows:
        arrived, started, done = (
            ensure_utc(row.arrived_at),
            ensure_utc(row.service_start_at),
            ensure_utc(row.service_completed_at),
        )
        if arrived and started:
            waits_minutes.append((started - arrived).total_seconds() / 60.0)
        if started and done:
            services_minutes.append((done - started).total_seconds() / 60.0)

    descriptor = statistics_service.describe(waits_minutes)
    descriptor["p90"] = (
        round(float(sorted(waits_minutes)[int(0.9 * (len(waits_minutes) - 1))]), 3) if waits_minutes else None
    )
    buckets = []
    if waits_minutes:
        arr = sorted(waits_minutes)
        edges = [arr[0] + (arr[-1] - arr[0]) * i / 6 for i in range(1, 6)] if arr[-1] > arr[0] else []
        counts = [0] * (len(edges) + 1)
        for value in arr:
            index = 0
            while index < len(edges) and value >= edges[index]:
                index += 1
            counts[index] += 1
        bounds = [arr[0], *edges, arr[-1]]
        buckets = [
            {"from_minutes": round(bounds[i], 2), "to_minutes": round(bounds[i + 1], 2), "count": counts[i]}
            for i in range(len(counts))
        ]

    return {
        "canteen_id": canteen_id,
        "days": days,
        "include_demo": include_demo,
        "n_service_records": len(rows),
        "waiting_time_minutes": descriptor,
        "service_time_minutes": statistics_service.describe(services_minutes),
        "distribution": buckets,
        "by_meal_period": statistics_service.meal_period_breakdown(db, include_demo=include_demo),
        "definition": "Waiting time = service_start_at − arrived_at (historical total wait, not a live estimate).",
    }


def best_times(
    db: Session, canteen_id: int = 1, days: int = 14, limit: int = 3, include_demo: bool = True
) -> dict[str, Any]:
    """Quietest upcoming half-hour windows derived from observed conditions."""
    rows = _rows_since(db, canteen_id, days, QueueObservation, include_demo=include_demo)
    if not rows:
        return {
            "canteen_id": canteen_id,
            "windows": [],
            "based_on_days": days,
            "note": "No observations recorded yet, so no visiting windows can be recommended.",
        }

    buckets: dict[int, list[QueueObservation]] = defaultdict(list)
    for row in rows:
        observed = ensure_utc(row.observed_at)
        if observed is None:
            continue
        local = observed.astimezone()
        slot = local.hour * 2 + (1 if local.minute >= 30 else 0)
        buckets[slot].append(row)

    now_local = datetime.now().astimezone()
    candidates = []
    for slot, items in buckets.items():
        hour, minute = divmod(slot * 30, 60)
        start_today = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        start = start_today if start_today > now_local else start_today + timedelta(days=1)
        measured = [r.remaining_wait_seconds / 60.0 for r in items if r.remaining_wait_seconds is not None]
        if len(measured) >= 2:
            expected = float(sum(measured)) / len(measured)
            method = "mean measured remaining wait for this window"
        else:
            expected = float(
                sum(
                    ml_service.fallback_seconds(
                        r.queue_length,
                        r.active_counters,
                        r.available_staff,
                        r.recent_avg_service_time_sec,
                        r.order_complexity,
                    )
                    for r in items
                )
                / (60.0 * len(items))
            )
            method = "queueing estimate from observed queue conditions"
        expected = round(expected, 1)
        candidates.append(
            {
                "start": start.isoformat(),
                "end": (start + timedelta(minutes=30)).isoformat(),
                "time_label": start.strftime("%H:%M"),
                "day_label": "today" if start.date() == now_local.date() else "tomorrow",
                "expected_wait_minutes": expected,
                "expected_queue_length": round(float(sum(r.queue_length for r in items)) / len(items), 1),
                "crowd_level": crowd_level_for_wait(expected * 60),
                "n_samples": len(items),
                "reliable": len(items) >= 5,
                "method": method,
            }
        )

    upcoming = [c for c in candidates if datetime.fromisoformat(c["start"]) - now_local <= timedelta(hours=24)]
    upcoming.sort(key=lambda c: c["expected_wait_minutes"])
    selected = upcoming[:limit]
    return {
        "canteen_id": canteen_id,
        "windows": selected,
        "based_on_days": days,
        "note": (
            "Windows are ranked by the expected wait observed in the same half-hour over the last "
            f"{days} days. Treat them as guidance, not a guarantee."
        ),
    }
