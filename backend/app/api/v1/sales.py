"""Sales, preparation and demand-forecast endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, status

from app.api.deps import AdminUser, DbSession
from app.schemas.meals import DemandForecastResponse, DemandPredictRequest, PreparationCreate, SaleCreate
from app.services import demand_service, meal_service

router = APIRouter(tags=["sales"])


@router.post("/sales", status_code=status.HTTP_201_CREATED, summary="Record sold portions")
def record_sale(payload: SaleCreate, db: DbSession, admin: AdminUser) -> dict[str, Any]:
    return meal_service.record_sale(db, payload, user=admin)


@router.get("/sales/history", summary="Per-item and daily sales history")
def sales_history(
    db: DbSession,
    admin: AdminUser,
    canteen_id: int = Query(1, ge=1),
    days: int = Query(14, ge=1, le=365),
    include_demo: bool = Query(True),
) -> dict[str, Any]:
    return meal_service.sales_history(db, canteen_id=canteen_id, days=days, include_demo=include_demo)


@router.post("/preparation", status_code=status.HTTP_201_CREATED, summary="Record prepared quantity")
def record_preparation(payload: PreparationCreate, db: DbSession, admin: AdminUser) -> dict[str, Any]:
    return meal_service.record_preparation(db, payload, user=admin)


@router.post("/demand/predict", response_model=DemandForecastResponse, summary="Forecast the next meal period")
def predict_demand(payload: DemandPredictRequest, db: DbSession, admin: AdminUser) -> dict[str, Any]:
    return demand_service.predict_demand(
        db,
        canteen_id=payload.canteen_id,
        target_date=payload.date,
        meal_period=payload.meal_period,
        include_demo=payload.include_demo,
        persist_user_id=admin.id,
        record_history=True,
    )


@router.get("/demand/history", summary="Forecast versus actual, prepared and discarded")
def demand_history(
    db: DbSession,
    admin: AdminUser,
    canteen_id: int = Query(1, ge=1),
    days: int = Query(14, ge=1, le=365),
    include_demo: bool = Query(True),
) -> dict[str, Any]:
    return demand_service.demand_history(
        db, canteen_id=canteen_id, days=days, include_demo=include_demo
    )
