"""Regression tests for bugs found during the logic audit.

Each test pins one behaviour that used to be wrong:

1. ``GET /meals`` without ``meal_period`` used to report one arbitrary meal period's
   prepared/sold quantities, and kept only one of an item's several menu rows.
2. Queue endpoints ignored ``include_demo=false``, so demo rows leaked into
   "real only" analytics.
3. The data-quality report counted "sold > prepared" and "sold + leftover > prepared"
   in the same counter, so ``sold_exceeds_prepared`` double-counted a single record.
4. ``GET /demand/history`` called a nonexistent ``ml_service.loads`` helper and
   returned HTTP 500 as soon as a stored forecast existed.
"""

from __future__ import annotations

from datetime import date, datetime, timezone


def _item(client, headers, name="Regression Thali"):
    response = client.post(
        "/api/v1/meals",
        json={
            "canteen_id": 1,
            "name": name,
            "category": "main",
            "price": 80.0,
            "is_vegetarian": True,
            "meal_periods": ["lunch", "dinner"],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_menu_without_period_reports_whole_day_totals(client, admin_headers):
    item = _item(client, admin_headers)
    day = date.today().isoformat()

    for period, prepared, sold in (("lunch", 30, 25), ("dinner", 20, 15)):
        assert (
            client.post(
                "/api/v1/preparation",
                json={
                    "canteen_id": 1,
                    "food_item_id": item["id"],
                    "date": day,
                    "meal_period": period,
                    "quantity_prepared": prepared,
                },
                headers=admin_headers,
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/sales",
                json={
                    "canteen_id": 1,
                    "food_item_id": item["id"],
                    "date": day,
                    "meal_period": period,
                    "quantity_sold": sold,
                },
                headers=admin_headers,
            ).status_code
            == 201
        )

    whole_day = client.get("/api/v1/meals").json()
    entry = next(row for row in whole_day if row["food_item_id"] == item["id"])
    assert entry["quantity_prepared"] == 50  # 30 + 20
    assert entry["quantity_sold"] == 40  # 25 + 15

    lunch_only = client.get("/api/v1/meals?meal_period=lunch").json()
    lunch_entry = next(row for row in lunch_only if row["food_item_id"] == item["id"])
    assert lunch_entry["quantity_prepared"] == 30
    assert lunch_entry["quantity_sold"] == 25


def test_queue_endpoints_respect_include_demo(client, db):
    from app.models import QueueObservation

    now = datetime.now(timezone.utc)
    for length, is_demo in ((4, True), (9, False)):
        db.add(
            QueueObservation(
                canteen_id=1,
                observed_at=now,
                queue_length=length,
                active_counters=3,
                available_staff=4,
                recent_avg_service_time_sec=45.0,
                order_complexity="mixed",
                meal_period="lunch",
                remaining_wait_seconds=length * 60,
                source="demo" if is_demo else "manual",
                is_demo=is_demo,
            )
        )
    db.commit()

    both = client.get("/api/v1/queue/history?include_demo=true").json()
    real_only = client.get("/api/v1/queue/history?include_demo=false").json()
    assert both["total_observations"] == 2
    assert real_only["total_observations"] == 1
    assert real_only["include_demo"] is False

    status = client.get("/api/v1/queue/current?include_demo=false").json()
    assert status["observation"] is not None
    assert status["observation"]["queue_length"] == 9  # the real row, not the demo one


def test_quality_report_separates_preparation_violations(client, admin_headers, db, food_item):
    from app.models import FoodPreparation, FoodWaste, MealSale

    today = date.today()
    db.add(
        FoodPreparation(
            canteen_id=1,
            food_item_id=food_item.id,
            date=today,
            meal_period="lunch",
            quantity_prepared=10,
            is_demo=False,
        )
    )
    db.add(
        MealSale(
            canteen_id=1,
            food_item_id=food_item.id,
            date=today,
            meal_period="lunch",
            quantity_sold=14,  # sold exceeds prepared
            unit_price=70.0,
            is_demo=False,
        )
    )
    db.add(
        FoodWaste(
            canteen_id=1,
            food_item_id=food_item.id,
            date=today,
            meal_period="lunch",
            quantity_leftover=5,
            quantity_discarded=2,
            quantity_donated=0,
            is_demo=False,
        )
    )
    db.commit()

    body = client.get("/api/v1/analytics/data-quality", headers=admin_headers).json()
    assert body["datasets"]["meal_sales"]["sold_exceeds_prepared"] == 1
    assert body["datasets"]["food_waste"]["sold_plus_leftover_exceeds_prepared"] == 1
    assert any("sold + leftover" in issue for issue in body["issues"])


def test_demand_history_returns_stored_forecasts(client, admin_headers, food_item):
    """Regression: the endpoint 500ed on ``ml_service.loads`` once a forecast existed."""
    today = date.today().isoformat()
    assert (
        client.post(
            "/api/v1/preparation",
            json={
                "canteen_id": 1,
                "food_item_id": food_item.id,
                "date": today,
                "meal_period": "lunch",
                "quantity_prepared": 40,
            },
            headers=admin_headers,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/sales",
            json={
                "canteen_id": 1,
                "food_item_id": food_item.id,
                "date": today,
                "meal_period": "lunch",
                "quantity_sold": 30,
            },
            headers=admin_headers,
        ).status_code
        == 201
    )

    forecast = client.post(
        "/api/v1/demand/predict",
        json={"canteen_id": 1, "meal_period": "lunch", "include_demo": True},
        headers=admin_headers,
    )
    assert forecast.status_code == 200, forecast.text

    history = client.get("/api/v1/demand/history?days=14&include_demo=false", headers=admin_headers)
    assert history.status_code == 200, history.text
    body = history.json()
    assert body["forecasts"][0]["total_predicted_portions"] >= 0
    assert body["rows"] and body["rows"][0]["date"] == today
