"""Aggregate router for API v1."""

from fastapi import APIRouter

from app.api.v1 import analytics, audit, auth, dashboard, data, health, meals, ml, queue, sales, waste

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(queue.router)
api_router.include_router(meals.router)
api_router.include_router(sales.router)
api_router.include_router(waste.router)
api_router.include_router(analytics.router)
api_router.include_router(ml.router)
api_router.include_router(data.router)
api_router.include_router(audit.router)

__all__ = ["api_router"]
