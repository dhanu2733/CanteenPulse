"""Audit trail endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.api.deps import AdminUser, DbSession
from app.services import audit_service

router = APIRouter(tags=["audit"])


@router.get("/audit", summary="Recent administrative and authentication events")
def recent(
    db: DbSession,
    admin: AdminUser,
    limit: int = Query(100, ge=1, le=500),
) -> dict[str, Any]:
    return audit_service.recent(db, limit=limit)
