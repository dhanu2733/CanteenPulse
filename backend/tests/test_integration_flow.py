"""Integration test: the student app, dashboard and admin actions stay consistent."""

from __future__ import annotations

from datetime import date


def test_end_to_end_operational_flow(client, admin_headers):
    # 1. administrator records queue conditions
    observation = client.post(
        "/api/v1/queue/observations",
        json={
            "canteen_id": 1,
            "queue_length": 16,
            "active_counters": 3,
            "available_staff": 4,
            "recent_avg_service_time_sec": 44.0,
            "order_complexity": "mixed",
            "meal_period": "lunch",
            "remaining_wait_minutes": 6.0,
            "notes": "integration test",
        },
        headers=admin_headers,
    )
    assert observation.status_code == 201
    observation_id = observation.json()["id"]

    # 2. the student client (unauthenticated) sees the same conditions
    student_view = client.get("/api/v1/queue/current")
    assert student_view.status_code == 200
    student_body = student_view.json()
    assert student_body["observation"]["id"] == observation_id
    assert student_body["is_stale"] is False
    assert student_body["crowd_level"] == student_body["prediction"]["crowd_level"]

    # 3. prediction is reproducible for the same conditions and states its provenance
    predict_payload = {
        "canteen_id": 1,
        "queue_length": student_body["observation"]["queue_length"],
        "active_counters": 3,
        "available_staff": 4,
        "recent_avg_service_time_sec": 44.0,
        "order_complexity": "mixed",
        "meal_period": "lunch",
    }
    first = client.post("/api/v1/queue/predict", json=predict_payload).json()
    second = client.post("/api/v1/queue/predict", json=predict_payload).json()
    assert first["estimated_remaining_wait_seconds"] == second["estimated_remaining_wait_seconds"]
    assert first["model_name"] and first["model_version"]

    # 4. the admin dashboard summary uses the same stored observation
    dashboard = client.get("/api/v1/dashboard/summary").json()
    assert dashboard["queue"]["queue_length"] == 16
    assert dashboard["queue"]["is_stale"] is False
    assert dashboard["data_source"]["demo_rows"] == 0
    assert dashboard["today"]["observations"] >= 1

    # 5. meal operations update sales and waste analytics
    item = client.post(
        "/api/v1/meals",
        json={"canteen_id": 1, "name": "Integration Thali", "category": "main", "price": 90.0},
        headers=admin_headers,
    ).json()
    today = date.today().isoformat()
    assert (
        client.post(
            "/api/v1/preparation",
            json={
                "canteen_id": 1,
                "food_item_id": item["id"],
                "date": today,
                "meal_period": "lunch",
                "quantity_prepared": 80,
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
                "date": today,
                "meal_period": "lunch",
                "quantity_sold": 62,
            },
            headers=admin_headers,
        ).status_code
        == 201
    )
    waste = client.post(
        "/api/v1/waste",
        json={
            "canteen_id": 1,
            "food_item_id": item["id"],
            "date": today,
            "meal_period": "lunch",
            "quantity_leftover": 18,
            "quantity_discarded": 6,
            "quantity_donated": 2,
        },
        headers=admin_headers,
    )
    assert waste.status_code == 201

    waste_analytics = client.get("/api/v1/waste/analytics?days=1", headers=admin_headers).json()
    assert waste_analytics["totals"]["quantity_prepared"] == 80
    assert waste_analytics["totals"]["quantity_leftover"] == 18
    assert waste_analytics["totals"]["quantity_discarded"] == 6
    assert waste_analytics["totals"]["potential_surplus"] == 10

    forecast = client.post(
        "/api/v1/demand/predict",
        json={"canteen_id": 1, "date": today, "meal_period": "lunch"},
        headers=admin_headers,
    ).json()
    assert any(entry["food_item_id"] == item["id"] for entry in forecast["items"])

    history = client.get("/api/v1/sales/history?days=1", headers=admin_headers).json()
    assert history["total_portions"] == 62

    # 6. admin actions are audited
    audit = client.get("/api/v1/audit", headers=admin_headers).json()
    actions = {entry["action"] for entry in audit["items"]}
    assert {"queue.observation_created", "sales.recorded", "waste.recorded"} <= actions

    # 7. readiness reflects database + model state
    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] is True
    assert ready.json()["wait_model"]["is_fallback"] is True
