"""Queue endpoints: live status, observations, predictions, history, best times."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import AdminUser, DbSession, OptionalUser
from app.schemas.queue import (
    ObservationCreate,
    ObservationRead,
    PredictResponse,
    QueuePredictRequest,
    ServiceRecordCreate,
    ServiceRecordRead,
)
from app.services import ml_service, queue_service

router = APIRouter(prefix="/queue", tags=["queue"])


@router.get("/current", summary="Latest recorded conditions plus prediction (public)")
def current(
    db: DbSession,
    canteen_id: int = Query(1, ge=1),
    include_demo: bool = Query(True, description="Include rows flagged is_demo"),
) -> dict[str, Any]:
    return queue_service.current_status(db, canteen_id=canteen_id, include_demo=include_demo)


@router.post("/observations", response_model=ObservationRead, status_code=status.HTTP_201_CREATED)
def create_observation(payload: ObservationCreate, db: DbSession, admin: AdminUser):
    """Record queue conditions. ``remaining_wait_minutes`` is the training label when measured."""
    return queue_service.create_observation(db, payload, user=admin)


@router.post("/predict", response_model=PredictResponse, summary="Stateless wait prediction")
def predict(payload: QueuePredictRequest, db: DbSession, user: OptionalUser) -> dict[str, Any]:
    return ml_service.predict_wait(
        db,
        queue_length=payload.queue_length,
        active_counters=payload.active_counters,
        available_staff=payload.available_staff,
        recent_avg_service_time_sec=payload.recent_avg_service_time_sec,
        order_complexity=payload.order_complexity,
        meal_period=payload.meal_period,
        at_time=payload.at_time,
        canteen_id=payload.canteen_id,
        persist=True,
        user_id=user.id if user else None,
    )


@router.get("/history", summary="Hourly and daily observation aggregates")
def history(
    db: DbSession,
    canteen_id: int = Query(1, ge=1),
    days: int = Query(7, ge=1, le=180),
    include_demo: bool = Query(True),
) -> dict[str, Any]:
    return queue_service.history(db, canteen_id=canteen_id, days=days, include_demo=include_demo)


@router.get("/best-times", summary="Quietest upcoming windows")
def best_times(
    db: DbSession,
    canteen_id: int = Query(1, ge=1),
    days: int = Query(14, ge=1, le=90),
    limit: int = Query(3, ge=1, le=10),
    include_demo: bool = Query(True),
) -> dict[str, Any]:
    return queue_service.best_times(
        db, canteen_id=canteen_id, days=days, limit=limit, include_demo=include_demo
    )


@router.post("/service-records", response_model=ServiceRecordRead, status_code=status.HTTP_201_CREATED)
def create_service_record(payload: ServiceRecordCreate, db: DbSession, admin: AdminUser):
    return queue_service.create_service_record(db, payload, user=admin)


@router.get("/stats", summary="Waiting-time statistics from service records")
def stats(
    db: DbSession,
    canteen_id: int = Query(1, ge=1),
    days: int = Query(30, ge=1, le=365),
    include_demo: bool = Query(True),
) -> dict[str, Any]:
    return queue_service.stats(db, canteen_id=canteen_id, days=days, include_demo=include_demo)
