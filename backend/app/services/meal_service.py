"""Menu, sales and preparation business logic."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import MEAL_PERIODS
from app.core.utils import local_today
from app.models import FoodItem, FoodPreparation, FoodWaste, MealSale, Menu, User
from app.schemas.meals import FoodItemCreate, FoodItemUpdate, PreparationCreate, SaleCreate
from app.services import audit_service

CATEGORY_FOR_PERIOD = {
    "breakfast": "breakfast",
    "lunch": "main",
    "snack": "snack",
    "dinner": "main",
}


def _today() -> date:
    return local_today()


def list_menu(
    db: Session,
    canteen_id: int = 1,
    target_date: date | None = None,
    meal_period: str | None = None,
    available_only: bool = False,
) -> list[dict[str, Any]]:
    """Menu entries for a date/period.

    Items without a published menu row are still reported (``menu_id: null``) with
    ``is_available`` taken from the item's active flag, so students are never shown
    an empty menu merely because nobody published one today.
    """
    day = target_date or _today()
    menu_stmt = select(Menu).where(Menu.canteen_id == canteen_id, Menu.date == day)
    if meal_period:
        menu_stmt = menu_stmt.where(Menu.meal_period == meal_period)
    # An item can have one menu row per meal period. Keep one deterministic row per item
    # (earliest period first, preferring an available row) instead of letting the last
    # iterated row silently win.
    menu_by_item: dict[int, Menu] = {}
    for row in sorted(
        db.scalars(menu_stmt),
        key=lambda r: (
            MEAL_PERIODS.index(r.meal_period) if r.meal_period in MEAL_PERIODS else len(MEAL_PERIODS),
            r.id,
        ),
    ):
        current = menu_by_item.get(row.food_item_id)
        if current is None or (not current.is_available and row.is_available):
            menu_by_item[row.food_item_id] = row

    items = list(
        db.scalars(
            select(FoodItem)
            .where(FoodItem.canteen_id == canteen_id, FoodItem.is_active.is_(True))
            .order_by(FoodItem.name)
        )
    )
    if not items:
        return []

    # Totals for the whole day when no period is requested, so the numbers on screen
    # never come from an arbitrary meal period.
    prepared_totals: dict[int, int] = defaultdict(int)
    prep_stmt = select(FoodPreparation).where(
        FoodPreparation.canteen_id == canteen_id, FoodPreparation.date == day
    )
    if meal_period:
        prep_stmt = prep_stmt.where(FoodPreparation.meal_period == meal_period)
    for row in db.scalars(prep_stmt):
        prepared_totals[row.food_item_id] += row.quantity_prepared

    sold_totals: dict[int, int] = defaultdict(int)
    sale_stmt = select(MealSale).where(MealSale.canteen_id == canteen_id, MealSale.date == day)
    if meal_period:
        sale_stmt = sale_stmt.where(MealSale.meal_period == meal_period)
    for row in db.scalars(sale_stmt):
        sold_totals[row.food_item_id] += row.quantity_sold

    output = []
    for item in items:
        menu = menu_by_item.get(item.id)
        entry = {
            "menu_id": menu.id if menu else None,
            "date": day,
            "meal_period": menu.meal_period if menu else (meal_period or "lunch"),
            "food_item_id": item.id,
            "name": item.name,
            "category": item.category,
            "price": float(menu.price_override) if menu and menu.price_override is not None else (
                float(item.price) if item.price is not None else None
            ),
            "is_available": menu.is_available if menu else item.is_active,
            "is_vegetarian": item.is_vegetarian,
            "quantity_prepared": prepared_totals[item.id] if item.id in prepared_totals else None,
            "quantity_sold": sold_totals[item.id] if item.id in sold_totals else None,
        }
        if available_only and not entry["is_available"]:
            continue
        output.append(entry)
    return output


def create_food_item(db: Session, payload: FoodItemCreate, user: User | None = None) -> FoodItem:
    existing = db.scalar(
        select(FoodItem).where(FoodItem.canteen_id == payload.canteen_id, FoodItem.name == payload.name)
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A food item named '{payload.name}' already exists for this canteen",
        )
    item = FoodItem(
        canteen_id=payload.canteen_id,
        name=payload.name,
        category=payload.category,
        price=payload.price,
        is_vegetarian=payload.is_vegetarian,
        is_active=True,
    )
    db.add(item)
    db.flush()

    periods = payload.meal_periods or ([payload.category] if payload.category in {"breakfast", "snack"} else [])
    day = payload.date or _today()
    for period in periods:
        if period not in {"breakfast", "lunch", "snack", "dinner"}:
            continue
        db.add(
            Menu(
                canteen_id=payload.canteen_id,
                food_item_id=item.id,
                date=day,
                meal_period=period,
                is_available=payload.is_available,
                price_override=None,
            )
        )
    db.commit()
    db.refresh(item)
    audit_service.log(
        db,
        action="meal.created",
        user=user,
        entity="food_items",
        entity_id=item.id,
        details={"name": item.name, "category": item.category, "price": str(item.price) if item.price else None},
    )
    return item


def update_food_item(db: Session, item_id: int, payload: FoodItemUpdate, user: User | None = None) -> dict[str, Any]:
    item = db.get(FoodItem, item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Food item does not exist")

    fields = payload.model_dump(exclude_unset=True)
    for field in ("name", "category", "price", "is_vegetarian", "is_active"):
        if field in fields and fields[field] is not None:
            setattr(item, field, fields[field])

    menu_updated = None
    if payload.date and payload.meal_period and (
        {"is_available", "price_override"} & payload.model_fields_set
    ):
        menu = db.scalar(
            select(Menu).where(
                Menu.food_item_id == item_id,
                Menu.date == payload.date,
                Menu.meal_period == payload.meal_period,
            )
        )
        if menu is None:
            menu = Menu(
                canteen_id=item.canteen_id,
                food_item_id=item_id,
                date=payload.date,
                meal_period=payload.meal_period,
            )
            db.add(menu)
        if payload.is_available is not None:
            menu.is_available = payload.is_available
        if "price_override" in payload.model_fields_set:
            menu.price_override = payload.price_override
        menu_updated = {"date": payload.date, "meal_period": payload.meal_period}

    db.commit()
    db.refresh(item)
    audit_service.log(
        db,
        action="meal.updated",
        user=user,
        entity="food_items",
        entity_id=item.id,
        details={**fields, "menu": menu_updated},
    )
    return {
        "id": item.id,
        "canteen_id": item.canteen_id,
        "name": item.name,
        "category": item.category,
        "price": float(item.price) if item.price is not None else None,
        "is_vegetarian": item.is_vegetarian,
        "is_active": item.is_active,
        "menu_updated": menu_updated,
    }


def record_sale(db: Session, payload: SaleCreate, user: User | None = None) -> dict[str, Any]:
    item = db.get(FoodItem, payload.food_item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Food item does not exist")
    prep = db.scalar(
        select(FoodPreparation).where(
            FoodPreparation.food_item_id == payload.food_item_id,
            FoodPreparation.date == payload.date,
            FoodPreparation.meal_period == payload.meal_period,
        )
    )
    if prep is not None and payload.quantity_sold > prep.quantity_prepared:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"quantity_sold ({payload.quantity_sold}) cannot exceed quantity_prepared "
                f"({prep.quantity_prepared}) for {item.name} on {payload.date} {payload.meal_period}"
            ),
        )

    sale = db.scalar(
        select(MealSale).where(
            MealSale.food_item_id == payload.food_item_id,
            MealSale.date == payload.date,
            MealSale.meal_period == payload.meal_period,
        )
    )
    created = sale is None
    if sale is None:
        sale = MealSale(
            canteen_id=payload.canteen_id,
            food_item_id=payload.food_item_id,
            date=payload.date,
            meal_period=payload.meal_period,
        )
        db.add(sale)
    sale.quantity_sold = payload.quantity_sold
    sale.unit_price = (
        payload.unit_price
        if payload.unit_price is not None
        else (float(item.price) if item.price is not None else None)
    )
    sale.is_demo = False
    db.commit()
    db.refresh(sale)
    audit_service.log(
        db,
        action="sales.recorded" if created else "sales.updated",
        user=user,
        entity="meal_sales",
        entity_id=sale.id,
        details={
            "food_item_id": sale.food_item_id,
            "date": str(sale.date),
            "meal_period": sale.meal_period,
            "quantity_sold": sale.quantity_sold,
        },
    )
    revenue = float(sale.quantity_sold) * float(sale.unit_price) if sale.unit_price is not None else None
    return {
        "id": sale.id,
        "food_item_id": sale.food_item_id,
        "food_item_name": item.name,
        "date": sale.date,
        "meal_period": sale.meal_period,
        "quantity_sold": sale.quantity_sold,
        "unit_price": float(sale.unit_price) if sale.unit_price is not None else None,
        "revenue": None if revenue is None else round(revenue, 2),
    }


def record_preparation(db: Session, payload: PreparationCreate, user: User | None = None) -> dict[str, Any]:
    item = db.get(FoodItem, payload.food_item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Food item does not exist")
    prep = db.scalar(
        select(FoodPreparation).where(
            FoodPreparation.food_item_id == payload.food_item_id,
            FoodPreparation.date == payload.date,
            FoodPreparation.meal_period == payload.meal_period,
        )
    )
    sales = db.scalar(
        select(MealSale).where(
            MealSale.food_item_id == payload.food_item_id,
            MealSale.date == payload.date,
            MealSale.meal_period == payload.meal_period,
        )
    )
    waste = db.scalar(
        select(FoodWaste).where(
            FoodWaste.food_item_id == payload.food_item_id,
            FoodWaste.date == payload.date,
            FoodWaste.meal_period == payload.meal_period,
        )
    )
    if sales is not None and payload.quantity_prepared < sales.quantity_sold:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"quantity_prepared ({payload.quantity_prepared}) cannot be less than recorded sales "
                f"({sales.quantity_sold}) for {item.name} on {payload.date} {payload.meal_period}"
            ),
        )
    if waste is not None and sales is not None:
        if payload.quantity_prepared < sales.quantity_sold + waste.quantity_leftover:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "quantity_prepared is smaller than sold + leftover already recorded for this meal "
                    f"({sales.quantity_sold} + {waste.quantity_leftover})"
                ),
            )

    created = prep is None
    if prep is None:
        prep = FoodPreparation(
            canteen_id=payload.canteen_id,
            food_item_id=payload.food_item_id,
            date=payload.date,
            meal_period=payload.meal_period,
        )
        db.add(prep)
    prep.quantity_prepared = payload.quantity_prepared
    prep.is_demo = False
    db.commit()
    db.refresh(prep)
    audit_service.log(
        db,
        action="preparation.recorded" if created else "preparation.updated",
        user=user,
        entity="food_preparation",
        entity_id=prep.id,
        details={
            "food_item_id": prep.food_item_id,
            "date": str(prep.date),
            "meal_period": prep.meal_period,
            "quantity_prepared": prep.quantity_prepared,
        },
    )
    return {
        "id": prep.id,
        "food_item_id": prep.food_item_id,
        "food_item_name": item.name,
        "date": prep.date,
        "meal_period": prep.meal_period,
        "quantity_prepared": prep.quantity_prepared,
    }


def sales_history(db: Session, canteen_id: int = 1, days: int = 14, include_demo: bool = True) -> dict[str, Any]:
    from datetime import timedelta

    since = _today() - timedelta(days=days)
    stmt = select(MealSale).where(MealSale.canteen_id == canteen_id, MealSale.date >= since)
    if not include_demo:
        stmt = stmt.where(MealSale.is_demo.is_(False))
    sales = list(db.scalars(stmt.order_by(MealSale.date)))
    names = {
        item.id: item.name
        for item in db.scalars(select(FoodItem).where(FoodItem.canteen_id == canteen_id))
    }
    rows = [
        {
            "date": sale.date,
            "meal_period": sale.meal_period,
            "food_item_id": sale.food_item_id,
            "food_item_name": names.get(sale.food_item_id, str(sale.food_item_id)),
            "quantity_sold": sale.quantity_sold,
            "unit_price": float(sale.unit_price) if sale.unit_price is not None else None,
            "revenue": round(float(sale.quantity_sold) * float(sale.unit_price), 2) if sale.unit_price is not None else None,
            "is_demo": sale.is_demo,
        }
        for sale in sales
    ]
    daily: dict[date, dict[str, float]] = {}
    for row in rows:
        bucket = daily.setdefault(row["date"], {"portions": 0, "revenue": 0.0})
        bucket["portions"] += row["quantity_sold"]
        bucket["revenue"] += row["revenue"] or 0.0
    return {
        "canteen_id": canteen_id,
        "days": days,
        "rows": rows,
        "daily": [
            {"date": day, "portions": int(values["portions"]), "revenue": round(values["revenue"], 2)}
            for day, values in sorted(daily.items())
        ],
        "total_portions": int(sum(row["quantity_sold"] for row in rows)),
        "total_revenue": round(sum((row["revenue"] or 0.0) for row in rows), 2),
    }
