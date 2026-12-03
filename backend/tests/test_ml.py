"""Machine-learning endpoints: honest fallback first, then real trained metrics."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import QueueObservation


def _insert_labelled_observations(db, count: int = 80):
    """Insert a learnable, deterministic-but-noisy wait pattern."""
    start = datetime.now(timezone.utc) - timedelta(days=count)
    for index in range(count):
        observed = start + timedelta(hours=6 * (index % 4), days=index // 4)
        queue_length = 4 + (index % 17)
        counters = 2 + (index % 3)
        service_time = 40 + (index % 20)
        wait = int(queue_length * service_time / counters * 1.15)
        db.add(
            QueueObservation(
                canteen_id=1,
                observed_at=min(observed, datetime.now(timezone.utc) - timedelta(minutes=10)),
                queue_length=queue_length,
                active_counters=counters,
                available_staff=counters + 1,
                recent_avg_service_time_sec=float(service_time),
                order_complexity="mixed",
                meal_period=["breakfast", "lunch", "snack", "dinner"][index % 4],
                remaining_wait_seconds=wait,
                source="manual",
                is_demo=False,
            )
        )
    db.commit()


def test_ml_status_reports_fallback_before_training(client):
    body = client.get("/api/v1/ml/status").json()
    assert body["wait_model"]["available"] is False
    assert body["wait_model"]["is_fallback"] is True
    assert body["wait_model"]["labelled_observations_available"] == 0
    assert body["demand_model"]["is_fallback"] is True


def test_training_with_too_few_samples_keeps_fallback(client, admin_headers, db):
    _insert_labelled_observations(db, count=10)
    response = client.post("/api/v1/ml/train?model=wait", headers=admin_headers)
    assert response.status_code == 200
    body = response.json()["wait"]
    assert body["status"] == "insufficient_data"
    assert body["n_samples"] == 10
    assert body["selected_model"] is None
    assert body["is_fallback"] is True


def test_training_reports_real_metrics_and_serves_model(client, admin_headers, db):
    _insert_labelled_observations(db, count=90)
    response = client.post("/api/v1/ml/train?model=wait", headers=admin_headers)
    assert response.status_code == 200, response.text
    body = response.json()["wait"]
    assert body["status"] in {"trained", "baseline_kept"}
    assert body["n_train"] + body["n_test"] == 90
    assert body["split"].startswith("chronological")

    metrics = body["models"]
    assert "historical_mean_baseline" in metrics
    for name in ("linear_regression", "decision_tree_cart"):
        assert name in metrics
        assert metrics[name]["n"] == body["n_test"]
        assert metrics[name]["mae_seconds"] >= 0
        assert metrics[name]["rmse_seconds"] >= metrics[name]["mae_seconds"] - 1e-6

    if body["status"] == "trained":
        prediction = client.post(
            "/api/v1/queue/predict",
            json={
                "canteen_id": 1,
                "queue_length": 12,
                "active_counters": 3,
                "available_staff": 4,
                "recent_avg_service_time_sec": 45,
                "order_complexity": "mixed",
                "meal_period": "lunch",
            },
        ).json()
        assert prediction["is_fallback"] is False
        assert prediction["model_version"] == body["model_version"]
        assert prediction["n_training_samples"] == 90

        status = client.get("/api/v1/ml/status").json()
        assert status["wait_model"]["available"] is True
        assert status["artifacts"], "artefact registry should list the saved model"


def test_evaluation_includes_crowd_classification_and_patterns(client, admin_headers, db):
    _insert_labelled_observations(db, count=90)
    body = client.get("/api/v1/ml/evaluation", headers=admin_headers).json()
    crowd = body["crowd_classification"]
    assert crowd["n_samples"] == 90
    assert "label_provenance" in crowd
    if crowd["status"] == "ok":
        models = crowd["models"]
        for name in ("knn", "decision_tree_classifier", "logistic_regression"):
            assert 0.0 <= models[name]["accuracy"] <= 1.0
            assert models[name]["confusion_matrix"]["labels"] == ["low", "moderate", "high"]
        assert any("queue_length" in rule for rule in crowd["decision_tree_rules"])
    else:
        assert crowd["status"] == "insufficient_data"

    patterns = client.get("/api/v1/analytics/patterns", headers=admin_headers).json()
    assert patterns["status"] in {"ok", "insufficient_data"}
    if patterns["status"] == "ok":
        assert patterns["n_clusters"] >= 2
        assert patterns["silhouette_score"] is None or -1.0 <= patterns["silhouette_score"] <= 1.0
        labels = {cluster["label"] for cluster in patterns["clusters"]}
        assert labels & {"quiet", "normal", "peak"}


def test_training_endpoint_is_admin_only(client, student_headers):
    assert client.post("/api/v1/ml/train", headers=student_headers).status_code == 403
    assert client.post("/api/v1/ml/train").status_code == 401
