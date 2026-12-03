"""Analytics and statistics endpoints (DSA04 Units III & IV)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.api.deps import AdminUser, DbSession
from app.services import data_service, ml_service, statistics_service

router = APIRouter(prefix="/analytics", tags=["analytics"])

Dataset = Literal["waits", "queue", "sales"]


@router.get("/descriptive", summary="Descriptive statistics for one dataset")
def descriptive(
    db: DbSession,
    admin: AdminUser,
    dataset: Dataset = Query("waits"),
    include_demo: bool = Query(True),
) -> dict[str, Any]:
    report = statistics_service.descriptive_report(db, include_demo=include_demo)
    if dataset == "waits":
        return {"dataset": "waits", **report["variables"]["waiting_time_minutes"], "generated_at": report["generated_at"], "population": report["population"]}
    if dataset == "queue":
        return {"dataset": "queue", **report["variables"]["queue_length"], "generated_at": report["generated_at"], "population": report["population"]}
    return {"dataset": "sales", **report["variables"]["portions_sold"], "generated_at": report["generated_at"], "population": report["population"]}


@router.get("/correlation", summary="Pearson correlation matrix with p-values")
def correlation(
    db: DbSession,
    admin: AdminUser,
    include_demo: bool = Query(True),
) -> dict[str, Any]:
    return statistics_service.correlation_report(db, include_demo=include_demo)


@router.get("/inference", summary="Before/after hypothesis test with CI and p-value")
def inference(
    db: DbSession,
    admin: AdminUser,
    include_demo: bool = Query(True),
) -> dict[str, Any]:
    return statistics_service.inference_report(db, include_demo=include_demo)


@router.get("/patterns", summary="K-means operating patterns with silhouette score")
def patterns(
    db: DbSession,
    admin: AdminUser,
    include_demo: bool = Query(True),
    n_clusters: int = Query(3, ge=2, le=6),
) -> dict[str, Any]:
    return ml_service.operating_patterns(db, include_demo=include_demo, n_clusters=n_clusters)


@router.get("/data-quality", summary="Data validation report")
def data_quality(
    db: DbSession,
    admin: AdminUser,
    include_demo: bool = Query(True),
) -> dict[str, Any]:
    return data_service.quality_report(db, include_demo=include_demo)


@router.get("/export", summary="Download a dataset as CSV")
def export(
    db: DbSession,
    admin: AdminUser,
    dataset: Literal["queue", "sales", "waste"] = Query("queue"),
    include_demo: bool = Query(True),
) -> Response:
    kind = {"queue": "queue_observations", "sales": "meal_sales", "waste": "food_waste"}[dataset]
    content = data_service.export_csv(db, kind=kind, include_demo=include_demo)
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="canteenpulse_{dataset}.csv"'},
    )
