"""Menu, sales, preparation, demand and waste tests."""

from __future__ import annotations

from datetime import date, timedelta


def _create_item(client, headers, name="Veg Biryani", price=70.0):
    response = client.post(
        "/api/v1/meals",
        json={
            "canteen_id": 1,
            "name": name,
            "category": "main",
            "price": price,
            "is_vegetarian": True,
            "meal_periods": ["lunch"],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_menu_public_and_admin_creation(client, admin_headers):
    item = _create_item(client, admin_headers)
    menu = client.get("/api/v1/meals?meal_period=lunch")
    assert menu.status_code == 200
    entries = menu.json()
    assert any(entry["food_item_id"] == item["id"] for entry in entries)
    entry = next(entry for entry in entries if entry["food_item_id"] == item["id"])
    assert entry["price"] == 70.0
    assert entry["is_available"] is True

    duplicate = client.post(
        "/api/v1/meals",
        json={"canteen_id": 1, "name": "Veg Biryani", "category": "main", "price": 70.0},
        headers=admin_headers,
    )
    assert duplicate.status_code == 409


def test_update_menu_availability_requires_date_and_period(client, admin_headers):
    item = _create_item(client, admin_headers, name="Paneer Wrap")
    missing_context = client.put(
        f"/api/v1/meals/{item['id']}", json={"is_available": False}, headers=admin_headers
    )
    assert missing_context.status_code == 422

    updated = client.put(
        f"/api/v1/meals/{item['id']}",
        json={"date": date.today().isoformat(), "meal_period": "lunch", "is_available": False},
        headers=admin_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["menu_updated"]["meal_period"] == "lunch"

    menu = client.get("/api/v1/meals?meal_period=lunch&available_only=true").json()
    assert all(entry["name"] != "Paneer Wrap" for entry in menu)


def test_sales_cannot_exceed_prepared_quantity(client, admin_headers):
    item = _create_item(client, admin_headers, name="Fried Rice")
    today = date.today().isoformat()

    preparation = client.post(
        "/api/v1/preparation",
        json={"canteen_id": 1, "food_item_id": item["id"], "date": today, "meal_period": "lunch", "quantity_prepared": 50},
        headers=admin_headers,
    )
    assert preparation.status_code == 201, preparation.text

    too_many = client.post(
        "/api/v1/sales",
        json={"canteen_id": 1, "food_item_id": item["id"], "date": today, "meal_period": "lunch", "quantity_sold": 60},
        headers=admin_headers,
    )
    assert too_many.status_code == 400
    assert "cannot exceed" in too_many.json()["error"]["message"]

    ok = client.post(
        "/api/v1/sales",
        json={"canteen_id": 1, "food_item_id": item["id"], "date": today, "meal_period": "lunch", "quantity_sold": 40},
        headers=admin_headers,
    )
    assert ok.status_code == 201
    assert ok.json()["revenue"] == 2800.0


def test_waste_accounting_keeps_leftover_and_discarded_separate(client, admin_headers):
    item = _create_item(client, admin_headers, name="Curd Rice")
    today = date.today().isoformat()
    client.post(
        "/api/v1/preparation",
        json={"canteen_id": 1, "food_item_id": item["id"], "date": today, "meal_period": "lunch", "quantity_prepared": 60},
        headers=admin_headers,
    )
    client.post(
        "/api/v1/sales",
        json={"canteen_id": 1, "food_item_id": item["id"], "date": today, "meal_period": "lunch", "quantity_sold": 45},
        headers=admin_headers,
    )

    over_accounted = client.post(
        "/api/v1/waste",
        json={
            "canteen_id": 1,
            "food_item_id": item["id"],
            "date": today,
            "meal_period": "lunch",
            "quantity_leftover": 15,
            "quantity_discarded": 10,
            "quantity_donated": 10,
        },
        headers=admin_headers,
    )
    assert over_accounted.status_code == 422

    recorded = client.post(
        "/api/v1/waste",
        json={
            "canteen_id": 1,
            "food_item_id": item["id"],
            "date": today,
            "meal_period": "lunch",
            "quantity_leftover": 15,
            "quantity_discarded": 5,
            "quantity_donated": 4,
        },
        headers=admin_headers,
    )
    assert recorded.status_code == 201, recorded.text
    body = recorded.json()
    assert body["quantity_leftover"] == 15
    assert body["waste_pct_of_prepared"] == 8.33
    assert body["potential_surplus"] == 6

    analytics = client.get("/api/v1/waste/analytics?days=7", headers=admin_headers)
    assert analytics.status_code == 200
    data = analytics.json()
    assert data["totals"]["quantity_prepared"] == 60
    assert data["totals"]["quantity_leftover"] == 15
    assert data["totals"]["quantity_discarded"] == 5
    assert data["totals"]["waste_pct_of_prepared"] == 8.33
    assert data["items"][0]["food_item_id"] == item["id"]


def test_waste_cannot_exceed_recorded_preparation(client, admin_headers):
    item = _create_item(client, admin_headers, name="Poha")
    today = date.today().isoformat()
    client.post(
        "/api/v1/preparation",
        json={"canteen_id": 1, "food_item_id": item["id"], "date": today, "meal_period": "lunch", "quantity_prepared": 30},
        headers=admin_headers,
    )
    client.post(
        "/api/v1/sales",
        json={"canteen_id": 1, "food_item_id": item["id"], "date": today, "meal_period": "lunch", "quantity_sold": 25},
        headers=admin_headers,
    )
    response = client.post(
        "/api/v1/waste",
        json={
            "canteen_id": 1,
            "food_item_id": item["id"],
            "date": today,
            "meal_period": "lunch",
            "quantity_leftover": 20,
            "quantity_discarded": 2,
        },
        headers=admin_headers,
    )
    assert response.status_code == 400
    assert "exceeds prepared" in response.json()["error"]["message"]


def test_demand_forecast_marks_baseline_and_is_advisory(client, admin_headers):
    item = _create_item(client, admin_headers, name="Lemon Rice")
    today = date.today()
    for offset in range(1, 6):
        day = (today - timedelta(days=offset)).isoformat()
        client.post(
            "/api/v1/preparation",
            json={"canteen_id": 1, "food_item_id": item["id"], "date": day, "meal_period": "lunch", "quantity_prepared": 40},
            headers=admin_headers,
        )
        client.post(
            "/api/v1/sales",
            json={"canteen_id": 1, "food_item_id": item["id"], "date": day, "meal_period": "lunch", "quantity_sold": 34},
            headers=admin_headers,
        )
    forecast = client.post(
        "/api/v1/demand/predict",
        json={"canteen_id": 1, "date": (today + timedelta(days=1)).isoformat(), "meal_period": "lunch"},
        headers=admin_headers,
    )
    assert forecast.status_code == 200, forecast.text
    body = forecast.json()
    assert body["is_fallback"] is True
    assert body["items"]
    entry = body["items"][0]
    assert entry["method"] == "historical_mean_baseline"
    assert entry["is_fallback"] is True
    assert entry["recommended_prepare"] >= entry["predicted_portions"]
    assert "advisory" in body["note"]


def test_sales_history_requires_admin(client, admin_headers):
    assert client.get("/api/v1/sales/history").status_code == 401
    response = client.get("/api/v1/sales/history", headers=admin_headers)
    assert response.status_code == 200
    assert "rows" in response.json()
