"""Food-waste analytics.

Leftovers (`quantity_leftover`) are *remaining* food and are never reported as
waste. Waste is `quantity_discarded`; `quantity_donated` is tracked separately.
Potential surplus is derived (unsold food), never stored as discarded.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.utils import iso, local_today, safe_div, utcnow
from app.models import FoodItem, FoodPreparation, FoodWaste, MealSale, User
from app.schemas.meals import WasteCreate
from app.services import audit_service


def _pct(numerator: float, denominator: float) -> float | None:
    if not denominator:
        return None
    return round(100.0 * numerator / denominator, 2)


def create_waste(db: Session, payload: WasteCreate, user: User | None = None) -> dict[str, Any]:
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
    sale = db.scalar(
        select(MealSale).where(
            MealSale.food_item_id == payload.food_item_id,
            MealSale.date == payload.date,
            MealSale.meal_period == payload.meal_period,
        )
    )
    if prep is not None and sale is not None:
        accounted = sale.quantity_sold + payload.quantity_leftover
        if accounted > prep.quantity_prepared:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"sold ({sale.quantity_sold}) + leftover ({payload.quantity_leftover}) exceeds "
                    f"prepared ({prep.quantity_prepared}) for {item.name} on {payload.date} "
                    f"{payload.meal_period}; fix the preparation or sales record first"
                ),
            )

    row = db.scalar(
        select(FoodWaste).where(
            FoodWaste.food_item_id == payload.food_item_id,
            FoodWaste.date == payload.date,
            FoodWaste.meal_period == payload.meal_period,
        )
    )
    created = row is None
    if row is None:
        row = FoodWaste(canteen_id=payload.canteen_id, food_item_id=payload.food_item_id)
        db.add(row)
    row.canteen_id = payload.canteen_id
    row.date = payload.date
    row.meal_period = payload.meal_period
    row.quantity_leftover = payload.quantity_leftover
    row.quantity_discarded = payload.quantity_discarded
    row.quantity_donated = payload.quantity_donated
    row.is_demo = False
    db.commit()
    db.refresh(row)

    audit_service.log(
        db,
        action="waste.recorded" if created else "waste.updated",
        user=user,
        entity="food_waste",
        entity_id=row.id,
        details={
            "food_item_id": row.food_item_id,
            "date": str(row.date),
            "meal_period": row.meal_period,
            "leftover": row.quantity_leftover,
            "discarded": row.quantity_discarded,
            "donated": row.quantity_donated,
        },
    )
    prepared = prep.quantity_prepared if prep is not None else None
    return {
        "id": row.id,
        "food_item_id": row.food_item_id,
        "food_item_name": item.name,
        "date": row.date,
        "meal_period": row.meal_period,
        "quantity_leftover": row.quantity_leftover,
        "quantity_discarded": row.quantity_discarded,
        "quantity_donated": row.quantity_donated,
        "quantity_prepared": prepared,
        "waste_pct_of_prepared": _pct(row.quantity_discarded, prepared or 0),
        "potential_surplus": max(row.quantity_leftover - row.quantity_discarded - row.quantity_donated, 0),
    }


def _range(db: Session, canteen_id: int, days: int, include_demo: bool = True):
    since = local_today() - timedelta(days=days)
    prep_stmt = select(FoodPreparation).where(
        FoodPreparation.canteen_id == canteen_id, FoodPreparation.date >= since
    )
    sale_stmt = select(MealSale).where(MealSale.canteen_id == canteen_id, MealSale.date >= since)
    waste_stmt = select(FoodWaste).where(FoodWaste.canteen_id == canteen_id, FoodWaste.date >= since)
    if not include_demo:
        prep_stmt = prep_stmt.where(FoodPreparation.is_demo.is_(False))
        sale_stmt = sale_stmt.where(MealSale.is_demo.is_(False))
        waste_stmt = waste_stmt.where(FoodWaste.is_demo.is_(False))
    return list(db.scalars(prep_stmt)), list(db.scalars(sale_stmt)), list(db.scalars(waste_stmt))


def analytics(db: Session, canteen_id: int = 1, days: int = 30, include_demo: bool = True) -> dict[str, Any]:
    preps, sales, wastes = _range(db, canteen_id, days, include_demo)
    names = {item.id: item.name for item in db.scalars(select(FoodItem).where(FoodItem.canteen_id == canteen_id))}

    prep_map = {(row.food_item_id, row.date, row.meal_period): row.quantity_prepared for row in preps}
    sale_map = {(row.food_item_id, row.date, row.meal_period): row.quantity_sold for row in sales}
    keys = sorted(set(prep_map) | set(sale_map) | {(r.food_item_id, r.date, r.meal_period) for r in wastes})

    entries: list[dict[str, Any]] = []
    for key in keys:
        item_id, day, period = key
        prepared = prep_map.get(key, 0)
        sold = sale_map.get(key, 0)
        waste_row = next((r for r in wastes if (r.food_item_id, r.date, r.meal_period) == key), None)
        leftover = waste_row.quantity_leftover if waste_row else 0
        discarded = waste_row.quantity_discarded if waste_row else 0
        donated = waste_row.quantity_donated if waste_row else 0
        entries.append(
            {
                "date": day,
                "week": f"{day.isocalendar()[0]}-W{day.isocalendar()[1]:02d}",
                "meal_period": period,
                "food_item_id": item_id,
                "food_item_name": names.get(item_id, str(item_id)),
                "quantity_prepared": prepared,
                "quantity_sold": sold,
                "quantity_leftover": leftover,
                "quantity_discarded": discarded,
                "quantity_donated": donated,
                "potential_surplus": max(leftover - discarded - donated, 0),
                "waste_pct_of_prepared": _pct(discarded, prepared),
                "sell_through_pct": _pct(sold, prepared),
                "stockout": bool(prepared > 0 and sold >= prepared and leftover == 0),
            }
        )

    def _aggregate(group_key) -> list[dict[str, Any]]:
        buckets: dict[Any, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        for entry in entries:
            bucket = buckets[group_key(entry)]
            bucket["prepared"] += entry["quantity_prepared"]
            bucket["sold"] += entry["quantity_sold"]
            bucket["leftover"] += entry["quantity_leftover"]
            bucket["discarded"] += entry["quantity_discarded"]
            bucket["donated"] += entry["quantity_donated"]
            bucket["surplus"] += entry["potential_surplus"]
            bucket["stockouts"] += 1 if entry["stockout"] else 0
        output = []
        for key, values in sorted(buckets.items()):
            label = key.isoformat() if isinstance(key, date) else str(key)
            output.append(
                {
                    "bucket": label,
                    "date": label if isinstance(key, date) else None,
                    "quantity_prepared": int(values["prepared"]),
                    "quantity_sold": int(values["sold"]),
                    "quantity_leftover": int(values["leftover"]),
                    "quantity_discarded": int(values["discarded"]),
                    "quantity_donated": int(values["donated"]),
                    "potential_surplus": int(values["surplus"]),
                    "waste_pct_of_prepared": _pct(values["discarded"], values["prepared"]),
                    "stockouts": int(values["stockouts"]),
                }
            )
        return output

    totals_prepared = sum(e["quantity_prepared"] for e in entries)
    totals_sold = sum(e["quantity_sold"] for e in entries)
    totals_leftover = sum(e["quantity_leftover"] for e in entries)
    totals_discarded = sum(e["quantity_discarded"] for e in entries)
    totals_donated = sum(e["quantity_donated"] for e in entries)
    totals_surplus = sum(e["potential_surplus"] for e in entries)

    # current window vs the equally long window before it
    previous_preps, previous_sales, previous_wastes = _range(db, canteen_id, days * 2, include_demo)
    cutoff = local_today() - timedelta(days=days)
    prev_prepared = sum(r.quantity_prepared for r in previous_preps if r.date < cutoff)
    prev_discarded = sum(r.quantity_discarded for r in previous_wastes if r.date < cutoff)
    prev_sold = sum(r.quantity_sold for r in previous_sales if r.date < cutoff)

    item_buckets: dict[int, dict[str, Any]] = defaultdict(lambda: defaultdict(float))
    for entry in entries:
        bucket = item_buckets[entry["food_item_id"]]
        bucket["name"] = entry["food_item_name"]
        bucket["prepared"] += entry["quantity_prepared"]
        bucket["sold"] += entry["quantity_sold"]
        bucket["leftover"] += entry["quantity_leftover"]
        bucket["discarded"] += entry["quantity_discarded"]
        bucket["donated"] += entry["quantity_donated"]
        bucket["stockouts"] += 1 if entry["stockout"] else 0

    item_breakdown = []
    for item_id, values in item_buckets.items():
        waste_pct = _pct(values["discarded"], values["prepared"])
        item_breakdown.append(
            {
                "food_item_id": item_id,
                "food_item_name": values["name"],
                "quantity_prepared": int(values["prepared"]),
                "quantity_sold": int(values["sold"]),
                "quantity_leftover": int(values["leftover"]),
                "quantity_discarded": int(values["discarded"]),
                "quantity_donated": int(values["donated"]),
                "waste_pct_of_prepared": waste_pct,
                "surplus_pct_of_prepared": _pct(values["leftover"], values["prepared"]),
                "stockout_days": int(values["stockouts"]),
            }
        )
    item_breakdown.sort(key=lambda row: (row["waste_pct_of_prepared"] or 0), reverse=True)

    recommendations = []
    for row in item_breakdown:
        if row["waste_pct_of_prepared"] is not None and row["waste_pct_of_prepared"] > 8 and row["quantity_prepared"] > 0:
            avg_daily = row["quantity_prepared"] / max(days, 1)
            suggestions = max(round(avg_daily * 0.1), 1)
            recommendations.append(
                {
                    "food_item_id": row["food_item_id"],
                    "food_item_name": row["food_item_name"],
                    "type": "reduce_preparation",
                    "message": (
                        f"{row['waste_pct_of_prepared']:.1f}% of prepared {row['food_item_name']} was "
                        f"discarded — consider preparing ~{suggestions} fewer portions per day."
                    ),
                }
            )
        if row["stockout_days"] >= 3:
            recommendations.append(
                {
                    "food_item_id": row["food_item_id"],
                    "food_item_name": row["food_item_name"],
                    "type": "increase_preparation",
                    "message": (
                        f"{row['food_item_name']} sold out on {row['stockout_days']} days in this window — "
                        "demand may be under-served."
                    ),
                }
            )

    return {
        "canteen_id": canteen_id,
        "days": days,
        "include_demo": include_demo,
        "generated_at": iso(utcnow()),
        "window_start": (local_today() - timedelta(days=days)).isoformat(),
        "totals": {
            "quantity_prepared": totals_prepared,
            "quantity_sold": totals_sold,
            "quantity_leftover": totals_leftover,
            "quantity_discarded": totals_discarded,
            "quantity_donated": totals_donated,
            "potential_surplus": totals_surplus,
            "waste_pct_of_prepared": _pct(totals_discarded, totals_prepared),
            "surplus_pct_of_prepared": _pct(totals_leftover, totals_prepared),
            "sell_through_pct": _pct(totals_sold, totals_prepared),
        },
        "previous_window": {
            "quantity_prepared": prev_prepared,
            "quantity_sold": prev_sold,
            "quantity_discarded": prev_discarded,
            "waste_pct_of_prepared": _pct(prev_discarded, prev_prepared),
        },
        "change_vs_previous": {
            "waste_pct_points": (
                round(
                    (_pct(totals_discarded, totals_prepared) or 0)
                    - (_pct(prev_discarded, prev_prepared) or 0),
                    2,
                )
                if totals_prepared and prev_prepared
                else None
            )
        },
        "daily": _aggregate(lambda e: e["date"]),
        "weekly": _aggregate(lambda e: e["week"]),
        "items": item_breakdown,
        "recommendations": recommendations,
        "definitions": {
            "leftover": "Food remaining after service; not waste by itself.",
            "discarded": "Food actually thrown away — this is the waste figure.",
            "donated": "Food given away instead of binned.",
            "potential_surplus": "Leftover minus discarded minus donated (what was at risk).",
            "waste_pct_of_prepared": "discarded / prepared × 100",
        },
        "note": "Recommendations are advisory; preparation quantities are never changed automatically.",
    }
