"""Dashboard summary endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.api.deps import DbSession
from app.services import dashboard_service

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", summary="Current conditions, today's operations and next-meal forecast")
def summary(
    db: DbSession,
    canteen_id: int = Query(1, ge=1),
    include_demo: bool = Query(True, description="Include rows flagged is_demo in analytics"),
) -> dict[str, Any]:
    return dashboard_service.summary(db, canteen_id=canteen_id, include_demo=include_demo)
