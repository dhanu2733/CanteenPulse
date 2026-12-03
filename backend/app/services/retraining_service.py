"""Scheduled model retraining with a durable, administrator-visible run log.

Design notes
------------
* The job retrains the **wait model** (the only model whose promotion rule is a
  baseline comparison). Demand models keep their own explicit admin trigger so a
  scheduled run cannot silently replace a good artefact with a worse one.
* Every attempt is written to ``model_training_runs`` *before* training starts, so
  a run that crashes or is killed still leaves evidence behind.
* Outcomes are the same strings the training service returns
  (``trained`` / ``baseline_kept`` / ``insufficient_data``) plus ``failed`` for an
  exception. Nothing is reported as trained unless an artefact was really saved.
* Only one run may execute at a time. A second trigger returns ``busy`` rather
  than queueing up duplicate training on a small canteen dataset.
* The scheduler is a single in-process background thread owned by the API
  process; ``RETRAIN_ENABLED=false`` turns it off entirely.
"""

from __future__ import annotations

import logging
import threading
from datetime import timedelta
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.utils import dumps, iso, loads, utcnow
from app.database.session import SessionLocal
from app.models import ModelTrainingRun
from app.services import ml_service

logger = logging.getLogger(__name__)

JOB_ID = "wait_model_retrain"
MODEL = "wait"

# ``threading.Lock`` cannot be inspected for ownership, so runs are simply
# rejected while one is in flight (the canteen dataset is small; overlapping
# training would only waste CPU and risk writing the artefact twice).
_RUN_LOCK = threading.Lock()
_scheduler: BackgroundScheduler | None = None


def _serialize(row: ModelTrainingRun) -> dict[str, Any]:
    return {
        "id": row.id,
        "model": row.model,
        "trigger": row.trigger_type,
        "status": row.status,
        "include_demo": row.include_demo,
        "started_at": iso(row.started_at),
        "finished_at": iso(row.finished_at),
        "duration_seconds": row.duration_seconds,
        "n_samples": row.n_samples,
        "n_train": row.n_train,
        "n_test": row.n_test,
        "selected_model": row.selected_model,
        "model_version": row.model_version,
        "beat_baseline": row.beat_baseline,
        "message": row.message,
        "error": row.error,
        "metrics": loads(row.metrics) if row.metrics else {},
    }


def run_retraining(
    db: Session,
    *,
    trigger: str = "manual",
    include_demo: bool | None = None,
    user: Any | None = None,
) -> dict[str, Any]:
    """Train the wait model once, recording the attempt and its outcome.

    ``include_demo=None`` follows ``DEMO_MODE``: a demo deployment trains on the
    demo rows it has, a real deployment trains on real rows only.
    """
    population_includes_demo = settings.DEMO_MODE if include_demo is None else bool(include_demo)

    if not _RUN_LOCK.acquire(blocking=False):
        return {
            "status": "busy",
            "trigger": trigger,
            "message": "A retraining run is already in progress; no second run was started.",
        }

    row = ModelTrainingRun(
        model=MODEL,
        trigger_type=trigger,
        status="running",
        include_demo=population_includes_demo,
        started_at=utcnow(),
        created_by=getattr(user, "id", None),
    )
    db.add(row)
    db.commit()
    run_id = row.id

    try:
        result = ml_service.train_wait_model(db, include_demo=population_includes_demo)
        finished = db.get(ModelTrainingRun, run_id)
        finished.status = str(result.get("status", "unknown"))
        finished.n_samples = result.get("n_samples")
        finished.n_train = result.get("n_train")
        finished.n_test = result.get("n_test")
        finished.selected_model = result.get("selected_model")
        finished.model_version = result.get("model_version")
        finished.beat_baseline = result.get("beat_baseline")
        finished.message = result.get("message")
        finished.metrics = dumps(
            {
                "models": result.get("models", {}),
                "baseline_model": result.get("baseline_model"),
                "split": result.get("split"),
            }
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001 - the run log must survive any failure
        logger.exception("Scheduled/manual retraining failed")
        db.rollback()
        failed = db.get(ModelTrainingRun, run_id)
        failed.status = "failed"
        failed.error = f"{type(exc).__name__}: {exc}"
        failed.message = "Retraining raised an exception; the previous artefact is unchanged."
        db.commit()
    finally:
        _RUN_LOCK.release()

    final = db.get(ModelTrainingRun, run_id)
    started = final.started_at
    finished_at = utcnow()
    final.finished_at = finished_at
    final.duration_seconds = (
        round((finished_at - started).total_seconds(), 3) if started is not None else None
    )
    db.commit()
    db.refresh(final)
    return _serialize(final)


def list_runs(db: Session, limit: int = 25) -> dict[str, Any]:
    rows = list(
        db.scalars(select(ModelTrainingRun).order_by(ModelTrainingRun.id.desc()).limit(limit))
    )
    total = db.query(ModelTrainingRun).count()
    return {"items": [_serialize(row) for row in rows], "total": total, "model": MODEL}


# --------------------------------------------------------------------------- #
# scheduler
# --------------------------------------------------------------------------- #
def _scheduled_job() -> None:
    """Entry point used by the scheduler: own session, never raise upwards."""
    db = SessionLocal()
    try:
        outcome = run_retraining(db, trigger="scheduled")
        logger.info("Scheduled retraining finished: %s", outcome.get("status"))
    except Exception:  # pragma: no cover - defensive, run_retraining already catches
        logger.exception("Scheduled retraining could not start")
    finally:
        db.close()


def start_scheduler() -> dict[str, Any]:
    """Start the periodic job once per process (no-op when disabled)."""
    global _scheduler
    if not settings.RETRAIN_ENABLED or _scheduler is not None:
        return scheduler_state()

    interval_seconds = max(int(settings.RETRAIN_INTERVAL_HOURS * 3600), 30)
    scheduler = BackgroundScheduler(timezone="UTC", daemon=True)
    scheduler.add_job(
        _scheduled_job,
        trigger="interval",
        seconds=interval_seconds,
        id=JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    _scheduler = scheduler
    logger.info("Retraining scheduler started: every %s seconds", interval_seconds)
    return scheduler_state()


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def scheduler_state() -> dict[str, Any]:
    job = _scheduler.get_job(JOB_ID) if _scheduler is not None else None
    next_run = getattr(job, "next_run_time", None) if job is not None else None
    return {
        "enabled": bool(_scheduler is not None and _scheduler.running),
        "configured": settings.RETRAIN_ENABLED,
        "job_id": JOB_ID,
        "model": MODEL,
        "interval_hours": settings.RETRAIN_INTERVAL_HOURS,
        "next_run_at": iso(next_run) if next_run is not None else None,
        "running_now": _RUN_LOCK.locked(),
        "note": (
            "Retraining runs in the API process and logs every attempt; set "
            "RETRAIN_ENABLED=false to disable it."
        ),
    }


def _next_interval_hint() -> str:  # pragma: no cover - documentation helper
    return str(timedelta(hours=settings.RETRAIN_INTERVAL_HOURS))
