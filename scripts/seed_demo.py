"""Populate the development database with clearly labelled DEMO DATA.

Every generated row carries ``is_demo=True`` and the queue observations use
``source="demo"``. The generator is deterministic (``--seed``) so results are
reproducible.

Usage (from the repository root)::

    python scripts/seed_demo.py                 # 60 days of synthetic operations
    python scripts/seed_demo.py --days 30       # shorter history
    python scripts/seed_demo.py --clear         # remove demo rows and stop

The synthetic generator is a *simulation*, not recorded canteen data. It exists
so the pipeline, dashboard and app can be demonstrated end to end before real
records are collected.
"""

from __future__ import annotations

import argparse
import math
import random
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.constants import ORDER_COMPLEXITY_FACTORS  # noqa: E402
from app.core.security import hash_password  # noqa: E402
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
    User,
)
from app.services import data_service  # noqa: E402


if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to a legacy code page
    sys.stdout.reconfigure(encoding="utf-8")

# (name, category, price, base lunch portions, served periods)
ITEMS: list[tuple[str, str, float, int, tuple[str, ...]]] = [
    ("Veg Biryani", "main", 70.0, 110, ("lunch", "dinner")),
    ("Paneer Butter Masala", "main", 85.0, 78, ("lunch", "dinner")),
    ("Veg Fried Rice", "main", 65.0, 86, ("lunch", "dinner")),
    ("Chicken Curry", "main", 110.0, 52, ("lunch", "dinner")),
    ("Masala Dosa", "breakfast", 50.0, 64, ("breakfast",)),
    ("Idli Vada", "breakfast", 35.0, 58, ("breakfast",)),
    ("Samosa", "snack", 20.0, 46, ("snack", "lunch")),
    ("Filter Coffee", "beverage", 15.0, 90, ("breakfast", "snack", "lunch", "dinner")),
]

PERIOD_WINDOWS = {
    "breakfast": (time(8, 0), time(10, 30)),
    "lunch": (time(11, 30), time(14, 30)),
    "snack": (time(16, 0), time(18, 0)),
    "dinner": (time(18, 30), time(21, 0)),
}

PERIOD_FACTOR = {"breakfast": 0.75, "lunch": 1.0, "dinner": 0.82, "snack": 0.55}
WEEKDAY_FACTOR = {0: 1.02, 1: 0.98, 2: 1.05, 3: 1.0, 4: 1.14, 5: 0.82, 6: 0.0}


def _local_midnight_today() -> datetime:
    now = datetime.now().astimezone()
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _to_utc(moment: datetime) -> datetime:
    return moment.astimezone(timezone.utc)


def ensure_users(db) -> tuple[User, User]:
    admin = db.scalar(select(User).where(User.email == "admin@campus.edu"))
    if admin is None:
        admin = User(
            email="admin@campus.edu",
            hashed_password=hash_password("Admin@12345"),
            full_name="Canteen Administrator",
            role="admin",
        )
        db.add(admin)
    student = db.scalar(select(User).where(User.email == "student@campus.edu"))
    if student is None:
        student = User(
            email="student@campus.edu",
            hashed_password=hash_password("Student@12345"),
            full_name="Demo Student",
            role="student",
        )
        db.add(student)
    db.commit()
    db.refresh(admin)
    db.refresh(student)
    return admin, student


def ensure_canteen(db) -> Canteen:
    canteen = db.scalar(select(Canteen).where(Canteen.name == "Main Canteen"))
    if canteen is None:
        canteen = Canteen(
            name="Main Canteen", location="Academic Block A", opening_time="08:00", closing_time="21:00"
        )
        db.add(canteen)
        db.commit()
        db.refresh(canteen)
    return canteen


def ensure_items(db, canteen: Canteen) -> dict[str, FoodItem]:
    items: dict[str, FoodItem] = {}
    for name, category, price, _base, _periods in ITEMS:
        item = db.scalar(select(FoodItem).where(FoodItem.canteen_id == canteen.id, FoodItem.name == name))
        if item is None:
            item = FoodItem(
                canteen_id=canteen.id,
                name=name,
                category=category,
                price=price,
                is_vegetarian=name != "Chicken Curry",
                is_active=True,
            )
            db.add(item)
            db.flush()
        items[name] = item
    db.commit()
    return items


def seed(days: int = 60, after_days: int = 20, seed_value: int = 42) -> dict[str, int]:
    rng = random.Random(seed_value)
    init_db()
    db = SessionLocal()
    counts = {"observations": 0, "service_records": 0, "sales": 0, "preparations": 0, "waste": 0, "menus": 0}
    try:
        # Re-running the seeder must be safe: drop only previously generated demo
        # rows first, otherwise the unique (item, date, period) keys raise IntegrityError.
        data_service.delete_demo_data(db)
        admin, _student = ensure_users(db)
        canteen = ensure_canteen(db)
        items = ensure_items(db, canteen)
        today = _local_midnight_today()

        for offset in range(days, -1, -1):
            day = (today - timedelta(days=offset)).date()
            weekday_factor = WEEKDAY_FACTOR[day.weekday()]
            if weekday_factor == 0:
                continue  # canteen closed on Sunday
            phase = "after" if offset <= after_days else "before"

            for period, (start, end) in PERIOD_WINDOWS.items():
                window_minutes = int((datetime.combine(day, end) - datetime.combine(day, start)).total_seconds() // 60)
                for name, _category, price, base, periods in ITEMS:
                    if period not in periods:
                        continue
                    item = items[name]
                    expected = (
                        base
                        * PERIOD_FACTOR[period]
                        * weekday_factor
                        * (1.03 if phase == "after" else 1.0)
                        * (1 + rng.uniform(-0.12, 0.12))
                    )
                    expected = max(expected, 4)
                    ratio = (1.06 if phase == "after" else 1.18) + rng.uniform(-0.04, 0.05)
                    prepared = max(int(round(expected * ratio)), 3)
                    demand = max(int(round(expected + rng.gauss(0, 3))), 0)
                    sold = min(demand, prepared)
                    leftover = prepared - sold

                    discard_rate = (0.18 if phase == "after" else 0.48) * rng.uniform(0.6, 1.15)
                    discarded = min(int(round(leftover * discard_rate)), leftover)
                    donated = int(round((leftover - discarded) * rng.uniform(0.2, 0.6)))
                    donated = min(donated, leftover - discarded)

                    db.add(
                        FoodPreparation(
                            canteen_id=canteen.id,
                            food_item_id=item.id,
                            date=day,
                            meal_period=period,
                            quantity_prepared=prepared,
                            is_demo=True,
                        )
                    )
                    db.add(
                        MealSale(
                            canteen_id=canteen.id,
                            food_item_id=item.id,
                            date=day,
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
                            date=day,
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

                # queue observations + service records for the recent window only
                if offset > 30:
                    continue
                peak_minute = window_minutes / 2
                for minute in range(0, window_minutes, 30):
                    observed_local = datetime.combine(day, start) + timedelta(minutes=minute)
                    observed_utc = _to_utc(observed_local)
                    if observed_utc > datetime.now(timezone.utc):
                        continue
                    curve = math.exp(-((minute - peak_minute) ** 2) / (2 * (window_minutes / 3.2) ** 2))
                    mean_queue = (16 if period == "lunch" else 12) * weekday_factor * (0.45 + 0.9 * curve)
                    queue_length = max(int(round(rng.gauss(mean_queue, 2.4))), 0)
                    counters = 3 if period == "lunch" else 2
                    staff = counters + rng.choice([1, 1, 2])
                    service_time = round(min(max(rng.gauss(48, 6), 30), 95), 1)
                    complexity = rng.choices(["simple", "mixed", "complex"], weights=[4, 5, 1])[0]
                    factor = ORDER_COMPLEXITY_FACTORS[complexity]
                    wait_seconds = queue_length * service_time * factor / counters
                    if phase == "after":
                        wait_seconds *= 0.72
                    wait_seconds *= (1 + rng.uniform(-0.12, 0.12))
                    wait_seconds = int(max(min(wait_seconds, 1800), 20))

                    db.add(
                        QueueObservation(
                            canteen_id=canteen.id,
                            observed_at=observed_utc,
                            queue_length=queue_length,
                            active_counters=counters,
                            available_staff=staff,
                            recent_avg_service_time_sec=service_time,
                            order_complexity=complexity,
                            meal_period=period,
                            remaining_wait_seconds=wait_seconds,
                            source="demo",
                            notes="DEMO DATA — synthetic queue observation",
                            is_demo=True,
                            created_by=admin.id,
                        )
                    )
                    counts["observations"] += 1

                for _ in range(10):
                    arrive_local = datetime.combine(day, start) + timedelta(
                        minutes=rng.uniform(0, window_minutes)
                    )
                    wait = rng.gauss(360 if period == "lunch" else 280, 90)
                    if phase == "after":
                        wait *= 0.68
                    wait = max(wait, 25)
                    service = rng.uniform(65, 150)
                    arrived = _to_utc(arrive_local)
                    started = arrived + timedelta(seconds=wait)
                    completed = started + timedelta(seconds=service)
                    if completed > datetime.now(timezone.utc):
                        continue
                    db.add(
                        ServiceRecord(
                            canteen_id=canteen.id,
                            arrived_at=arrived,
                            service_start_at=started,
                            service_completed_at=completed,
                            order_size=rng.choice([1, 1, 2, 2, 3]),
                            meal_period=period,
                            counter_id=f"C{rng.randint(1, 3)}",
                            operational_phase=phase,
                            is_demo=True,
                        )
                    )
                    counts["service_records"] += 1

        # make sure the student app has a fresh observation to show
        latest = db.scalar(
            select(QueueObservation).order_by(QueueObservation.observed_at.desc()).limit(1)
        )
        now = datetime.now(timezone.utc)
        if latest is None or (now - latest.observed_at.replace(tzinfo=timezone.utc)).total_seconds() > 1200:
            db.add(
                QueueObservation(
                    canteen_id=canteen.id,
                    observed_at=now - timedelta(minutes=4),
                    queue_length=11,
                    active_counters=3,
                    available_staff=4,
                    recent_avg_service_time_sec=46.0,
                    order_complexity="mixed",
                    meal_period="lunch",
                    remaining_wait_seconds=210,
                    source="demo",
                    notes="DEMO DATA — synthetic current-condition snapshot",
                    is_demo=True,
                    created_by=admin.id,
                )
            )
            counts["observations"] += 1

        # publish a menu for today and the coming days
        for day_offset in range(0, 4):
            day = today.date() + timedelta(days=day_offset)
            for name, _category, price, _base, periods in ITEMS:
                for period in periods:
                    exists = db.scalar(
                        select(Menu).where(
                            Menu.food_item_id == items[name].id,
                            Menu.date == day,
                            Menu.meal_period == period,
                        )
                    )
                    if exists is None:
                        db.add(
                            Menu(
                                canteen_id=canteen.id,
                                food_item_id=items[name].id,
                                date=day,
                                meal_period=period,
                                is_available=True,
                                price_override=None,
                            )
                        )
                        counts["menus"] += 1

        db.commit()
        counts["users"] = 2
        counts["items"] = len(items)
        return counts
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed CanteenPulse with labelled synthetic demo data")
    parser.add_argument("--days", type=int, default=60, help="Days of synthetic history (default 60)")
    parser.add_argument("--after-days", type=int, default=20, help="Trailing days marked operational_phase=after")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility")
    parser.add_argument("--clear", action="store_true", help="Delete demo rows only, then exit")
    args = parser.parse_args()

    init_db()
    if args.clear:
        db = SessionLocal()
        try:
            print(data_service.delete_demo_data(db)["deleted"])
        finally:
            db.close()
        return

    counts = seed(days=args.days, after_days=args.after_days, seed_value=args.seed)
    print("DEMO DATA loaded (all rows flagged is_demo=true):")
    for key, value in counts.items():
        print(f"  {key:<16} {value}")
    print("\nLogin: admin@campus.edu / Admin@12345   ·   student@campus.edu / Student@12345")


if __name__ == "__main__":
    main()
