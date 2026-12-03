"""CSV import/export, data quality and demo-data tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def _upload(client, headers, kind, csv_text, dry_run=False, is_demo=False):
    return client.post(
        f"/api/v1/data/import?kind={kind}&dry_run={str(dry_run).lower()}&is_demo={str(is_demo).lower()}",
        files={"file": (f"{kind}.csv", csv_text.encode("utf-8"), "text/csv")},
        headers=headers,
    )


def test_templates_expose_the_expected_headers(client, admin_headers):
    for kind in ("queue_observations", "service_records", "food_preparation", "meal_sales", "food_waste"):
        response = client.get(f"/api/v1/data/templates/{kind}", headers=admin_headers)
        assert response.status_code == 200
        assert response.text.strip().endswith(kind.split("_")[0]) is False  # header-only file
        assert len(response.text.strip().splitlines()) == 1


def test_queue_observation_import_validates_rows(client, admin_headers):
    observed = (datetime.now(timezone.utc) - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    good = (
        "canteen_id,observed_at,queue_length,active_counters,available_staff,"
        "recent_avg_service_time_sec,order_complexity,meal_period,remaining_wait_minutes,source,notes\n"
        f"1,{observed},12,3,4,45,mixed,lunch,6.5,manual,imported\n"
    )
    response = _upload(client, admin_headers, "queue_observations", good)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["inserted"] == 1
    assert body["skipped"] == 0

    current = client.get("/api/v1/queue/current").json()
    assert current["observation"]["notes"] == "imported"
    assert current["observation"]["remaining_wait_seconds"] == 390


def test_import_reports_bad_rows_without_failing_the_batch(client, admin_headers):
    observed = (datetime.now(timezone.utc) - timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
    csv_text = (
        "canteen_id,observed_at,queue_length,active_counters,available_staff,"
        "recent_avg_service_time_sec,order_complexity,meal_period,remaining_wait_minutes,source,notes\n"
        f"1,{observed},8,2,3,40,mixed,lunch,,manual,valid\n"
        f"1,{observed},-4,2,3,40,mixed,lunch,,manual,negative queue\n"
    )
    body = _upload(client, admin_headers, "queue_observations", csv_text).json()
    assert body["inserted"] == 1
    assert body["skipped"] == 1
    assert body["errors"][0]["row"] == 3


def test_missing_required_header_is_rejected(client, admin_headers):
    response = _upload(client, admin_headers, "meal_sales", "canteen_id,date\n1,2026-01-01\n")
    assert response.status_code == 400
    assert "missing required column" in response.json()["error"]["message"]


def test_dry_run_writes_nothing(client, admin_headers):
    observed = (datetime.now(timezone.utc) - timedelta(minutes=25)).strftime("%Y-%m-%dT%H:%M:%SZ")
    csv_text = (
        "canteen_id,observed_at,queue_length,active_counters,available_staff,"
        "recent_avg_service_time_sec,order_complexity,meal_period,remaining_wait_minutes,source,notes\n"
        f"1,{observed},9,2,3,44,mixed,lunch,,manual,dry-run row\n"
    )
    body = _upload(client, admin_headers, "queue_observations", csv_text, dry_run=True).json()
    assert body["inserted"] == 1
    assert client.get("/api/v1/queue/current").json()["observation"] is None


def test_export_and_demo_deletion(client, admin_headers):
    demo_csv = (
        "canteen_id,observed_at,queue_length,active_counters,available_staff,"
        "recent_avg_service_time_sec,order_complexity,meal_period,remaining_wait_minutes,source,notes\n"
        f"1,{(datetime.now(timezone.utc) - timedelta(minutes=10)).strftime('%Y-%m-%dT%H:%M:%SZ')},"
        "6,2,3,42,mixed,lunch,,manual,DEMO DATA row\n"
    )
    imported = _upload(client, admin_headers, "queue_observations", demo_csv, is_demo=True).json()
    assert imported["inserted"] == 1
    assert imported["is_demo"] is True

    export_all = client.get("/api/v1/data/export/queue_observations", headers=admin_headers)
    assert export_all.status_code == 200
    assert "queue_length" in export_all.text

    real_only = client.get(
        "/api/v1/data/export/queue_observations?include_demo=false", headers=admin_headers
    )
    assert len(real_only.text.strip().splitlines()) == 1  # header only

    deleted = client.request("DELETE", "/api/v1/data/demo", headers=admin_headers)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"]["queue_observations"] == 1


def test_data_quality_report(client, admin_headers, db, food_item):
    from app.models import FoodPreparation, MealSale

    db.add(
        FoodPreparation(
            canteen_id=1,
            food_item_id=food_item.id,
            date=datetime.now(timezone.utc).date(),
            meal_period="lunch",
            quantity_prepared=10,
            is_demo=False,
        )
    )
    db.add(
        MealSale(
            canteen_id=1,
            food_item_id=food_item.id,
            date=datetime.now(timezone.utc).date(),
            meal_period="lunch",
            quantity_sold=14,
            unit_price=70.0,
            is_demo=False,
        )
    )
    db.commit()

    body = client.get("/api/v1/analytics/data-quality", headers=admin_headers).json()
    assert body["status"] == "attention_needed"
    assert body["datasets"]["meal_sales"]["sold_exceeds_prepared"] >= 1
    assert body["datasets"]["queue_observations"]["rows"] == 0
    assert any("preparation" in issue for issue in body["issues"])
