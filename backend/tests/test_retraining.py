"""Retraining job: recorded runs, honest outcomes, RBAC and schedule reporting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import QueueObservation


def _seed_observations(db, count: int = 45) -> None:
    base = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    for index in range(count):
        db.add(
            QueueObservation(
                canteen_id=1,
                observed_at=base + timedelta(minutes=15 * index),
                queue_length=2 + index % 12,
                active_counters=2,
                available_staff=3,
                recent_avg_service_time_sec=45.0,
                order_complexity="mixed",
                meal_period="lunch",
                remaining_wait_seconds=60 + (index % 12) * 30,
                source="demo",
                is_demo=True,
            )
        )
    db.commit()


def test_manual_retraining_is_recorded(client, db, admin_headers):
    _seed_observations(db, 45)

    response = client.post("/api/v1/ml/retrain", headers=admin_headers)
    assert response.status_code == 200, response.text
    run = response.json()

    assert run["trigger"] == "manual"
    assert run["status"] in {"trained", "baseline_kept"}
    assert run["model_version"]
    assert run["n_samples"] == 45
    assert run["n_train"] + run["n_test"] == 45
    assert run["finished_at"] is not None
    assert run["duration_seconds"] is not None and run["duration_seconds"] >= 0
    assert run["metrics"]["baseline_model"] == "historical_mean_baseline"

    history = client.get("/api/v1/ml/training-runs", headers=admin_headers)
    assert history.status_code == 200
    payload = history.json()
    assert payload["total"] == 1
    assert payload["items"][0]["id"] == run["id"]
    assert payload["items"][0]["status"] == run["status"]


def test_retraining_without_data_reports_insufficient_data(client, admin_headers):
    response = client.post("/api/v1/ml/retrain", headers=admin_headers)
    assert response.status_code == 200, response.text
    run = response.json()

    assert run["status"] == "insufficient_data"
    assert run["n_samples"] == 0
    assert run["model_version"] == "baseline-formula-v1"
    assert "at least 30" in run["message"]


def test_retraining_endpoints_require_admin(client, student_headers):
    assert client.post("/api/v1/ml/retrain", headers=student_headers).status_code == 403
    assert client.get("/api/v1/ml/training-runs", headers=student_headers).status_code == 403
    assert client.post("/api/v1/ml/retrain").status_code == 401


def test_schedule_is_reported_even_when_disabled(client, admin_headers):
    payload = client.get("/api/v1/ml/training-runs", headers=admin_headers).json()

    assert payload["items"] == []
    assert payload["schedule"]["job_id"] == "wait_model_retrain"
    # Tests set RETRAIN_ENABLED=false so no background thread is spawned.
    assert payload["schedule"]["enabled"] is False
    assert payload["schedule"]["configured"] is False
