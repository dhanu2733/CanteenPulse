"""Seed today's operational data so a live demo shows current numbers.

``seed_demo.py`` generates a multi-week history that ends on the day it was run,
so a demo held a few days later shows empty "today" panels: zero portions sold,
no waste percentage, a stale queue. This script fills in *today* only.

It is idempotent: it deletes today's demo rows in the five operational tables and
recreates them. Everything it writes is flagged ``is_demo=True``, and queue
observations use ``source="demo"``, so nothing is ever presented as a real
measurement.

Usage::

    python scripts/seed_demo_today.py
    python scripts/seed_demo_today.py --period lunch --seed 7
    python scripts/seed_demo_today.py --clear

Portions are derived from the last 14 recorded days for the same meal period, so
today's numbers continue the existing pattern instead of looking invented.
"""

from __future__ import annotations

import argparse
import random
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _path in (str(ROOT), str(ROOT / "backend")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from sqlalchemy import select  # noqa: E402

from app.core.utils import local_today  # noqa: E402
from app.database.session import SessionLocal, init_db  # noqa: E402
from app.models import (  # noqa: E402
    Canteen,
    FoodItem,
    FoodPreparation,
    FoodWaste,
    MealSale,
    Menu,
    QueueObservation,
    ServiceRecord,
)

# Queue length through the service window, oldest first. Peaks mid-window and
# settles, which is what a lunch counter actually looks like.
QUEUE_CURVE = (7, 9, 12, 16, 18, 15, 11, 9)


def _local_midnight_today() -> datetime:
    return datetime.combine(local_today(), time.min).astimezone()


def _to_utc(moment: datetime) -> datetime:
    return moment.astimezone(timezone.utc)


def _is_today(moment: datetime) -> bool:
    return moment.date() == local_today()


def clear_today(db) -> dict[str, int]:
    """Remove today's demo rows from the operational tables."""
    removed = {"observations": 0, "service_records": 0, "preparations": 0, "sales": 0, "waste": 0}

    for row in list(db.scalars(select(QueueObservation).where(QueueObservation.is_demo.is_(True)))):
        if _is_today(row.observed_at):
            db.delete(row)
            removed["observations"] += 1

    for row in list(db.scalars(select(ServiceRecord).where(ServiceRecord.is_demo.is_(True)))):
        if _is_today(row.arrived_at):
            db.delete(row)
            removed["service_records"] += 1

    today = local_today()
    for model, key in (
        (FoodPreparation, "preparations"),
        (MealSale, "sales"),
        (FoodWaste, "waste"),
    ):
        for row in list(db.scalars(select(model).where(model.is_demo.is_(True), model.date == today))):
            db.delete(row)
            removed[key] += 1

    db.commit()
    return removed


def _recent_average_sold(db, canteen_id: int, period: str, days: int = 14) -> dict[int, float]:
    """Mean portions sold per item over the last ``days`` recorded days."""
    since = local_today() - timedelta(days=days)
    rows = db.scalars(
        select(MealSale).where(
            MealSale.canteen_id == canteen_id,
            MealSale.meal_period == period,
            MealSale.date >= since,
        )
    )
    totals: dict[int, list[int]] = {}
    for row in rows:
        totals.setdefault(row.food_item_id, []).append(row.quantity_sold)
    return {item_id: sum(values) / len(values) for item_id, values in totals.items() if values}


def seed_today(period: str = "lunch", seed_value: int = 7) -> dict[str, int]:
    rng = random.Random(seed_value)
    init_db()
    db = SessionLocal()
    counts = {
        "observations": 0,
        "service_records": 0,
        "preparations": 0,
        "sales": 0,
        "waste": 0,
        "menu_entries": 0,
    }
    try:
        cleared = clear_today(db)
        if any(cleared.values()):
            print(f"Cleared today's demo rows: {cleared}")

        canteen = db.scalar(select(Canteen).order_by(Canteen.id))
        if canteen is None:
            raise SystemExit("No canteen found. Run scripts/seed_demo.py first.")

        items = list(
            db.scalars(
                select(FoodItem).where(
                    FoodItem.canteen_id == canteen.id, FoodItem.is_active.is_(True)
                ).order_by(FoodItem.name)
            )
        )
        if not items:
            raise SystemExit("No active food items. Run scripts/seed_demo.py first.")

        today = local_today()
        anchor = datetime.now().astimezone().replace(second=0, microsecond=0)

        # ---- today's menu, so the Meal Management page and student menu work --
        for item in items:
            exists = db.scalar(
                select(Menu).where(
                    Menu.food_item_id == item.id, Menu.date == today, Menu.meal_period == period
                )
            )
            if exists is None:
                db.add(
                    Menu(
                        canteen_id=canteen.id,
                        food_item_id=item.id,
                        date=today,
                        meal_period=period,
                        is_available=True,
                    )
                )
                counts["menu_entries"] += 1

        # ---- queue observations across the service window ------------------- #
        total = len(QUEUE_CURVE)
        for index, queue_length in enumerate(QUEUE_CURVE):
            minutes_ago = 3 + (total - 1 - index) * 20
            observed = anchor - timedelta(minutes=minutes_ago)
            counters = 4 if queue_length >= 12 else 3
            staff = counters + 1
            service_time = 40.0 + rng.uniform(-6, 10)
            # Measured forward wait: roughly queue length spread across counters.
            wait_seconds = int(round(queue_length * service_time / counters * rng.uniform(0.85, 1.15)))
            db.add(
                QueueObservation(
                    canteen_id=canteen.id,
                    observed_at=_to_utc(observed),
                    queue_length=queue_length,
                    active_counters=counters,
                    available_staff=staff,
                    recent_avg_service_time_sec=round(service_time, 1),
                    order_complexity="complex" if queue_length >= 16 else "mixed",
                    meal_period=period,
                    remaining_wait_seconds=wait_seconds,
                    source="demo",
                    notes="Demo observation generated for a walkthrough.",
                    is_demo=True,
                )
            )
            counts["observations"] += 1

        # ---- service records: arrival, wait, service ------------------------ #
        for _ in range(26):
            minutes_ago = rng.uniform(5, 170)
            arrived = anchor - timedelta(minutes=minutes_ago)
            # Waits are short at the start and end of the window, longer at the peak.
            peak = 1.0 - abs(minutes_ago - 85) / 85
            wait_minutes = max(0.6, 1.5 + peak * rng.uniform(2.5, 6.5))
            started = arrived + timedelta(minutes=wait_minutes)
            completed = started + timedelta(minutes=rng.uniform(1.2, 3.4))
            db.add(
                ServiceRecord(
                    canteen_id=canteen.id,
                    arrived_at=_to_utc(arrived),
                    service_start_at=_to_utc(started),
                    service_completed_at=_to_utc(completed),
                    order_size=rng.choice([1, 2, 2, 3]),
                    meal_period=period,
                    counter_id=rng.choice(["C1", "C2", "C3"]),
                    operational_phase="after",
                    is_demo=True,
                )
            )
            counts["service_records"] += 1

        # ---- preparation, sales and waste, following the recent pattern ----- #
        averages = _recent_average_sold(db, canteen.id, period)
        for item in items:
            expected = averages.get(item.id, 40.0)
            prepared = max(int(round(expected * rng.uniform(1.08, 1.22))), 6)
            demand = max(int(round(expected * rng.uniform(0.92, 1.12))), 0)
            sold = min(demand, prepared)
            leftover = prepared - sold
            discarded = min(int(round(leftover * rng.uniform(0.25, 0.5))), leftover)
            donated = min(int(round((leftover - discarded) * rng.uniform(0.2, 0.5))), leftover - discarded)
            price = float(item.price) if item.price is not None else 50.0

            db.add(
                FoodPreparation(
                    canteen_id=canteen.id,
                    food_item_id=item.id,
                    date=today,
                    meal_period=period,
                    quantity_prepared=prepared,
                    is_demo=True,
                )
            )
            db.add(
                MealSale(
                    canteen_id=canteen.id,
                    food_item_id=item.id,
                    date=today,
                    meal_period=period,
                    quantity_sold=sold,
                    unit_price=price,
                    is_demo=True,
                )
            )
            db.add(
                FoodWaste(
                    canteen_id=canteen.id,
                    food_item_id=item.id,
                    date=today,
                    meal_period=period,
                    quantity_leftover=leftover,
                    quantity_discarded=discarded,
                    quantity_donated=donated,
                    is_demo=True,
                )
            )
            counts["preparations"] += 1
            counts["sales"] += 1
            counts["waste"] += 1

        db.commit()
    finally:
        db.close()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed today's demo operations data")
    parser.add_argument("--period", default="lunch", choices=["breakfast", "lunch", "snack", "dinner"])
    parser.add_argument("--seed", type=int, default=7, help="Random seed for repeatable output")
    parser.add_argument("--clear", action="store_true", help="Only remove today's demo rows")
    args = parser.parse_args()

    if args.clear:
        init_db()
        db = SessionLocal()
        try:
            print(f"Removed: {clear_today(db)}")
        finally:
            db.close()
        return

    counts = seed_today(period=args.period, seed_value=args.seed)
    print(f"Seeded today ({local_today()}, {args.period}):")
    for key, value in counts.items():
        print(f"  {key:<16} {value}")
    print("\nAll rows are flagged is_demo=True. Remove with --clear or DELETE /api/v1/data/demo.")


if __name__ == "__main__":
    main()
