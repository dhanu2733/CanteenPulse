"""Queue observation, prediction and history tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def _payload(**overrides):
    payload = {
        "canteen_id": 1,
        "queue_length": 14,
        "active_counters": 3,
        "available_staff": 4,
        "recent_avg_service_time_sec": 45.0,
        "order_complexity": "mixed",
        "meal_period": "lunch",
        "source": "manual",
        "notes": "lunch rush",
    }
    payload.update(overrides)
    return payload


def test_public_current_without_data_is_explicit(client):
    response = client.get("/api/v1/queue/current")
    assert response.status_code == 200
    body = response.json()
    assert body["observation"] is None
    assert body["prediction"] is None
    assert body["is_stale"] is True
    assert "No queue observation" in body["source_notice"]


def test_admin_can_record_observation_and_student_reads_it(client, admin_headers):
    created = client.post("/api/v1/queue/observations", json=_payload(), headers=admin_headers)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["is_demo"] is False
    assert body["queue_length"] == 14

    current = client.get("/api/v1/queue/current")
    assert current.status_code == 200
    status = current.json()
    assert status["observation"]["id"] == body["id"]
    assert status["is_stale"] is False
    assert status["crowd_level"] in {"low", "moderate", "high"}
    assert status["prediction"]["is_fallback"] is True
    assert status["prediction"]["model_name"] == "queueing_formula"
    assert "label_rule" in status


def test_observation_validation_rules(client, admin_headers):
    negative = client.post("/api/v1/queue/observations", json=_payload(queue_length=-1), headers=admin_headers)
    assert negative.status_code == 422

    implausible = client.post(
        "/api/v1/queue/observations", json=_payload(active_counters=9, available_staff=1), headers=admin_headers
    )
    assert implausible.status_code == 422

    future = client.post(
        "/api/v1/queue/observations",
        json=_payload(observed_at=(datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()),
        headers=admin_headers,
    )
    assert future.status_code == 422


def test_measurement_label_is_stored_in_seconds(client, admin_headers):
    response = client.post(
        "/api/v1/queue/observations",
        json=_payload(remaining_wait_minutes=7.5),
        headers=admin_headers,
    )
    assert response.status_code == 201
    assert response.json()["remaining_wait_seconds"] == 450


def test_predict_endpoint_returns_documented_fields(client):
    response = client.post(
        "/api/v1/queue/predict",
        json={
            "canteen_id": 1,
            "queue_length": 20,
            "active_counters": 2,
            "available_staff": 3,
            "recent_avg_service_time_sec": 50,
            "order_complexity": "complex",
            "meal_period": "dinner",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["is_fallback"] is True
    assert body["estimated_remaining_wait_seconds"] > 0
    assert body["confidence_lower_seconds"] <= body["estimated_remaining_wait_seconds"]
    assert body["confidence_upper_seconds"] >= body["estimated_remaining_wait_seconds"]
    assert body["label_rule"]
    assert body["inputs_echo"]["queue_length"] == 20


def test_history_and_best_times_aggregate_observations(client, admin_headers):
    for minutes_ago in (200, 170, 140, 110):
        observed = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
        response = client.post(
            "/api/v1/queue/observations",
            json=_payload(observed_at=observed.isoformat(), queue_length=10 + minutes_ago // 30),
            headers=admin_headers,
        )
        assert response.status_code == 201, response.text

    history = client.get("/api/v1/queue/history?days=2")
    assert history.status_code == 200
    assert history.json()["total_observations"] == 4
    assert len(history.json()["hourly"]) >= 1

    best = client.get("/api/v1/queue/best-times?days=2&limit=2")
    assert best.status_code == 200
    windows = best.json()["windows"]
    assert 1 <= len(windows) <= 2
    for window in windows:
        assert window["crowd_level"] in {"low", "moderate", "high"}
        assert window["n_samples"] >= 1


def test_service_record_chronology_is_validated(client, admin_headers):
    now = datetime.now(timezone.utc)
    bad = client.post(
        "/api/v1/queue/service-records",
        json={
            "canteen_id": 1,
            "arrived_at": now.isoformat(),
            "service_start_at": (now - timedelta(minutes=5)).isoformat(),
            "service_completed_at": now.isoformat(),
            "meal_period": "lunch",
        },
        headers=admin_headers,
    )
    assert bad.status_code == 422

    good = client.post(
        "/api/v1/queue/service-records",
        json={
            "canteen_id": 1,
            "arrived_at": now.isoformat(),
            "service_start_at": (now + timedelta(minutes=4)).isoformat(),
            "service_completed_at": (now + timedelta(minutes=5)).isoformat(),
            "order_size": 2,
            "meal_period": "lunch",
            "operational_phase": "before",
        },
        headers=admin_headers,
    )
    assert good.status_code == 201, good.text
    assert good.json()["operational_phase"] == "before"
