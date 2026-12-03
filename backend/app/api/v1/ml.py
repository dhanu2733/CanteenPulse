"""Machine-learning endpoints: status, evaluation, training, prediction history."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.api.deps import AdminUser, DbSession
from app.models import PredictionHistory
from app.services import audit_service, demand_service, ml_service, retraining_service
from app.core.utils import iso, loads

router = APIRouter(prefix="/ml", tags=["machine learning"])


@router.get("/status", summary="Model availability, sample counts and fallback state (public)")
def status(db: DbSession) -> dict[str, Any]:
    wait = ml_service.wait_model_status(db)
    artifact = demand_service.load_demand_artifact()
    demand = {
        "available": artifact is not None,
        "model_version": (artifact or {}).get("version", demand_service.FALLBACK_VERSION),
        "trained_at": (artifact or {}).get("trained_at"),
        "is_fallback": artifact is None,
        "n_series_trained": len((artifact or {}).get("series", {})),
        "note": (
            "Per item/meal-period forecasts use trained regressors where they beat the baseline."
            if artifact
            else "No demand artefact yet; forecasts use historical means and say so."
        ),
    }
    return {
        "wait_model": wait,
        "demand_model": demand,
        "retraining": retraining_service.scheduler_state(),
        "artifacts": ml_service.artifact_registry(),
        "demo_mode": True,
        "rules": [
            "Chronological train/test split",
            "Scalers fitted on training data only",
            "Baseline comparison required before promotion",
            "Fallback used when data is insufficient",
        ],
    }


@router.get("/evaluation", summary="Per-model test metrics and limitations")
def evaluation(
    db: DbSession,
    admin: AdminUser,
    include_demo: bool = Query(True),
) -> dict[str, Any]:
    return ml_service.evaluation_report(db, include_demo=include_demo)


@router.post("/train", summary="Train models synchronously and report test metrics")
def train(
    db: DbSession,
    admin: AdminUser,
    model: Literal["wait", "demand", "all"] = Query("all"),
) -> dict[str, Any]:
    result: dict[str, Any] = {"requested": model}
    if model in {"wait", "all"}:
        result["wait"] = ml_service.train_wait_model(db, include_demo=True)
    if model in {"demand", "all"}:
        result["demand"] = demand_service.train_demand_models(db, include_demo=True)
    audit_service.log(
        db,
        action="ml.train",
        user=admin,
        entity="ml",
        entity_id=model,
        details={
            key: value.get("status")
            for key, value in result.items()
            if isinstance(value, dict)
        },
    )
    return result


@router.post("/retrain", summary="Run one retraining pass now and record it in the log")
def retrain(
    db: DbSession,
    admin: AdminUser,
    include_demo: bool | None = Query(
        None, description="Population override; defaults to DEMO_MODE"
    ),
) -> dict[str, Any]:
    run = retraining_service.run_retraining(
        db, trigger="manual", include_demo=include_demo, user=admin
    )
    if run.get("status") == "busy":
        raise HTTPException(status_code=409, detail=str(run.get("message")))
    audit_service.log(
        db,
        action="ml.retrain",
        user=admin,
        entity="model_training_runs",
        entity_id=run.get("id"),
        details={
            "status": run.get("status"),
            "trigger": "manual",
            "model_version": run.get("model_version"),
        },
    )
    return run


@router.get("/training-runs", summary="Retraining history and the next scheduled run")
def training_runs(
    db: DbSession,
    admin: AdminUser,
    limit: int = Query(25, ge=1, le=200),
) -> dict[str, Any]:
    payload = retraining_service.list_runs(db, limit=limit)
    payload["schedule"] = retraining_service.scheduler_state()
    return payload


@router.get("/predictions", summary="Recent prediction history")
def predictions(
    db: DbSession,
    admin: AdminUser,
    limit: int = Query(50, ge=1, le=500),
) -> dict[str, Any]:
    rows = list(
        db.scalars(select(PredictionHistory).order_by(PredictionHistory.created_at.desc()).limit(limit))
    )
    return {
        "items": [
            {
                "id": row.id,
                "prediction_type": row.prediction_type,
                "model_name": row.model_name,
                "model_version": row.model_version,
                "is_fallback": row.is_fallback,
                "input": loads(row.input_payload),
                "output": loads(row.output_payload),
                "created_at": iso(row.created_at),
            }
            for row in rows
        ],
        "total": len(rows),
    }


@router.get("/models", summary="Saved artefact registry")
def models(db: DbSession, admin: AdminUser) -> dict[str, Any]:
    return {"artifacts": ml_service.artifact_registry(), "directory": str(ml_service._artifact_dir())}
