"""Data management: CSV import/export, templates and demo deletion."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile, status

from app.api.deps import AdminUser, DbSession
from app.services import data_service

router = APIRouter(prefix="/data", tags=["data management"])


@router.post("/import", summary="Validate and load a CSV file")
async def import_csv(
    db: DbSession,
    admin: AdminUser,
    kind: str = Query(..., description="queue_observations | service_records | food_preparation | meal_sales | food_waste"),
    file: UploadFile = File(...),
    dry_run: bool = Query(False, description="Validate only; roll back instead of writing"),
    is_demo: bool = Query(False, description="Flag imported rows as DEMO DATA"),
) -> dict[str, Any]:
    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="CSV exceeds the 5 MB limit"
        )
    if not content.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")
    return data_service.import_csv(
        db, kind=kind, content=content, dry_run=dry_run, is_demo=is_demo, user=admin
    )


@router.get("/templates/{kind}", summary="CSV template with the expected header row")
def template(kind: str) -> Response:
    return Response(
        content=data_service.template_csv(kind),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{kind}_template.csv"'},
    )


@router.get("/export/{kind}", summary="Export a dataset as CSV")
def export(
    db: DbSession,
    admin: AdminUser,
    kind: str,
    include_demo: bool = Query(True),
) -> Response:
    content = data_service.export_csv(db, kind=kind, include_demo=include_demo)
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{kind}.csv"'},
    )


@router.delete("/demo", summary="Delete every row flagged is_demo=true")
def delete_demo(db: DbSession, admin: AdminUser) -> dict[str, Any]:
    return data_service.delete_demo_data(db, user=admin)
