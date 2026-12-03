"""Statistics endpoints driven by real inserted records."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def _add_service_record(db, wait_minutes: float, phase: str | None):
    arrived = datetime.now(timezone.utc) - timedelta(hours=3)
    started = arrived + timedelta(minutes=wait_minutes)
    completed = started + timedelta(minutes=2)
    from app.models import ServiceRecord

    db.add(
        ServiceRecord(
            canteen_id=1,
            arrived_at=arrived,
            service_start_at=started,
            service_completed_at=completed,
            order_size=1,
            meal_period="lunch",
            counter_id="C1",
            operational_phase=phase,
            is_demo=False,
        )
    )
    db.commit()


def test_descriptive_statistics_report_zero_sample_honestly(client, admin_headers):
    response = client.get("/api/v1/analytics/descriptive?dataset=waits", headers=admin_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["dataset"] == "waits"
    assert body["stats"]["n"] == 0
    assert "No valid observations" in body["stats"]["note"]


def test_inference_reports_insufficient_data_before_intervention(client, admin_headers, db):
    for wait in (6.0, 7.0, 8.0):
        _add_service_record(db, wait, "before")
    response = client.get("/api/v1/analytics/inference", headers=admin_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "insufficient_data"
    assert body["sample_size"]["before"] == 3
    assert body["sample_size"]["after"] == 0
    assert "h0" in body and "h1" in body


def test_inference_returns_test_statistic_ci_and_interpretation(client, admin_headers, db):
    for wait in (10.0, 11.0, 9.5, 12.0, 10.5, 11.5):
        _add_service_record(db, wait, "before")
    for wait in (6.0, 6.5, 5.5, 7.0, 6.2, 5.8):
        _add_service_record(db, wait, "after")

    body = client.get("/api/v1/analytics/inference", headers=admin_headers).json()
    assert body["status"] == "ok"
    assert body["sample_size"] == {"before": 6, "after": 6}
    assert body["test"]["name"] == "Welch t-test"
    assert 0.0 <= body["test"]["p_value"] <= 1.0
    assert body["test"]["significant_at_0.05"] is True
    assert body["point_estimate"]["direction"] == "decrease"
    ci = body["confidence_interval_95"]
    assert ci["low_seconds"] < body["point_estimate"]["mean_difference_seconds"] < ci["high_seconds"]
    assert "limitations" in body and len(body["limitations"]) >= 3
    assert body["robustness"]["name"] == "Mann-Whitney U"


def test_descriptive_and_correlation_use_inserted_observations(client, admin_headers, db):
    from app.models import QueueObservation

    base = datetime.now(timezone.utc) - timedelta(days=1)
    for index in range(12):
        db.add(
            QueueObservation(
                canteen_id=1,
                observed_at=base + timedelta(minutes=20 * index),
                queue_length=5 + index,
                active_counters=3,
                available_staff=4,
                recent_avg_service_time_sec=45.0,
                order_complexity="mixed",
                meal_period="lunch",
                remaining_wait_seconds=60 * (4 + index),
                source="manual",
                is_demo=False,
            )
        )
    db.commit()

    descriptive = client.get("/api/v1/analytics/descriptive?dataset=queue", headers=admin_headers).json()
    assert descriptive["stats"]["n"] == 12
    assert descriptive["stats"]["mean"] == 10.5
    assert descriptive["stats"]["std_dev"] is not None

    correlation = client.get("/api/v1/analytics/correlation", headers=admin_headers).json()
    assert correlation["n"] == 12
    r = correlation["matrix"]["queue_length"]["remaining_wait_minutes"]
    assert 0.99 < r <= 1.0
    assert correlation["p_values"]["queue_length"]["remaining_wait_minutes"] < 0.01
    cov = correlation["covariance_matrix"]
    assert cov["queue_length"]["remaining_wait_minutes"] == cov["remaining_wait_minutes"]["queue_length"]
    assert cov["queue_length"]["queue_length"] > 0


def test_operating_patterns_needs_multiple_profiles(client, admin_headers):
    body = client.get("/api/v1/analytics/patterns", headers=admin_headers).json()
    assert body["status"] == "insufficient_data"
    assert body["clusters"] == []
