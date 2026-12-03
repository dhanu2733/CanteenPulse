"""Food-waste endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, status

from app.api.deps import AdminUser, DbSession
from app.schemas.meals import WasteCreate
from app.services import waste_service

router = APIRouter(prefix="/waste", tags=["waste"])


@router.post("", status_code=status.HTTP_201_CREATED, summary="Record leftovers, discarded and donated food")
def record_waste(payload: WasteCreate, db: DbSession, admin: AdminUser) -> dict[str, Any]:
    return waste_service.create_waste(db, payload, user=admin)


@router.get("/analytics", summary="Waste, surplus and sell-through analytics")
def analytics(
    db: DbSession,
    admin: AdminUser,
    canteen_id: int = Query(1, ge=1),
    days: int = Query(30, ge=1, le=365),
    include_demo: bool = Query(True),
) -> dict[str, Any]:
    return waste_service.analytics(db, canteen_id=canteen_id, days=days, include_demo=include_demo)
