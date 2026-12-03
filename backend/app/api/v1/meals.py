"""Menu endpoints."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Query, status

from app.api.deps import AdminUser, DbSession
from app.schemas.meals import FoodItemCreate, FoodItemRead, FoodItemUpdate, MenuEntryRead
from app.services import meal_service

router = APIRouter(prefix="/meals", tags=["meals"])


@router.get("", response_model=list[MenuEntryRead], summary="Menu for a date and meal period (public)")
def list_meals(
    db: DbSession,
    canteen_id: int = Query(1, ge=1),
    target_date: date | None = Query(None, alias="date"),
    meal_period: str | None = Query(None, pattern="^(breakfast|lunch|snack|dinner)$"),
    available_only: bool = Query(False),
) -> list[dict[str, Any]]:
    return meal_service.list_menu(
        db,
        canteen_id=canteen_id,
        target_date=target_date,
        meal_period=meal_period,
        available_only=available_only,
    )


@router.post("", response_model=FoodItemRead, status_code=status.HTTP_201_CREATED)
def create_meal(payload: FoodItemCreate, db: DbSession, admin: AdminUser):
    return meal_service.create_food_item(db, payload, user=admin)


@router.put("/{meal_id}", summary="Update a food item and optionally today's menu availability")
def update_meal(meal_id: int, payload: FoodItemUpdate, db: DbSession, admin: AdminUser) -> dict[str, Any]:
    return meal_service.update_food_item(db, meal_id, payload, user=admin)


@router.get("/{meal_id}", summary="Food item detail (public)")
def get_meal(meal_id: int, db: DbSession) -> dict[str, Any]:
    from fastapi import HTTPException
    from sqlalchemy import select

    from app.models import FoodItem, Menu

    item = db.get(FoodItem, meal_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Food item does not exist")
    menus = list(db.scalars(select(Menu).where(Menu.food_item_id == meal_id)))
    return {
        "id": item.id,
        "canteen_id": item.canteen_id,
        "name": item.name,
        "category": item.category,
        "price": float(item.price) if item.price is not None else None,
        "is_vegetarian": item.is_vegetarian,
        "is_active": item.is_active,
        "menu_entries": [
            {
                "id": row.id,
                "date": row.date,
                "meal_period": row.meal_period,
                "is_available": row.is_available,
                "price_override": float(row.price_override) if row.price_override is not None else None,
            }
            for row in sorted(menus, key=lambda r: (r.date, r.meal_period))
        ],
    }
