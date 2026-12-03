"""Readiness probe: database round-trip plus model state."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import DbSession
from app.schemas.common import ReadyResponse
from app.services import demand_service, ml_service

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/ready", response_model=ReadyResponse, summary="Readiness probe")
def ready(db: DbSession) -> ReadyResponse:
    try:
        db.execute(text("SELECT 1"))
        database = True
    except Exception:  # pragma: no cover - connectivity failure
        database = False

    demand_artifact = demand_service.load_demand_artifact()
    return ReadyResponse(
        status="ready" if database else "degraded",
        database=database,
        wait_model=ml_service.wait_model_status(db),
        demand_model={
            "available": demand_artifact is not None,
            "model_version": (demand_artifact or {}).get("version", demand_service.FALLBACK_VERSION),
            "is_fallback": demand_artifact is None,
        },
    )
