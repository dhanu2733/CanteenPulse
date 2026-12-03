"""CanteenPulse API entry point.

Run locally with::

    cd backend && uvicorn app.main:app --reload
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1 import api_router
from app.core.config import settings
from app.database.session import init_db
from app.schemas.common import HealthResponse
from app.services.retraining_service import shutdown_scheduler, start_scheduler

DESCRIPTION = """
Central API for the CanteenPulse platform.

* Student Android client and administrator Streamlit dashboard both use these endpoints.
* Queue estimates are produced by a trained model **or** a documented baseline fallback.
* Every prediction states its model name, version, sample count and whether it is a fallback.
* Demo rows are flagged with `is_demo=true` and never mixed silently with real records.
"""


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Create missing tables on startup (Alembic remains authoritative for prod).

    The retraining scheduler is started here so that a single API process owns the
    job, and stopped again on shutdown so reloads do not leave threads behind.
    """
    init_db()
    start_scheduler()
    try:
        yield
    finally:
        shutdown_scheduler()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=DESCRIPTION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Render every HTTP error through one envelope: ``{"error": {...}}``."""
    detail = exc.detail
    payload: dict = {
        "error": {
            "code": exc.status_code,
            "message": detail if isinstance(detail, str) else "Request failed",
        }
    }
    if not isinstance(detail, str):
        payload["error"]["details"] = jsonable_encoder(detail)
    return JSONResponse(status_code=exc.status_code, content=payload, headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": 422,
                "message": "Validation failed",
                "details": jsonable_encoder(exc.errors()),
            }
        },
    )


@app.get("/health", response_model=HealthResponse, tags=["health"], summary="Liveness probe")
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        app=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENV,
    )


app.include_router(api_router, prefix="/api/v1")
