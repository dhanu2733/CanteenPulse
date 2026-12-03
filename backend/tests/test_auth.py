"""Authentication, token and role-based access control tests."""

from __future__ import annotations


def test_register_then_login(client):
    register = client.post(
        "/api/v1/auth/register",
        json={
            "email": "new.student@campus.edu",
            "password": "LongEnough1!",
            "full_name": "New Student",
            "role": "student",
        },
    )
    assert register.status_code == 201, register.text
    assert register.json()["role"] == "student"
    assert "hashed_password" not in register.json()

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "new.student@campus.edu", "password": "LongEnough1!"},
    )
    assert login.status_code == 200
    body = login.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0
    assert body["user"]["email"] == "new.student@campus.edu"

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "new.student@campus.edu"


def test_duplicate_email_is_rejected(client):
    payload = {"email": "dup@campus.edu", "password": "LongEnough1!", "full_name": "Dup User"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    second = client.post("/api/v1/auth/register", json=payload)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == 409


def test_short_password_is_rejected_with_validation_envelope(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "x@campus.edu", "password": "short", "full_name": "X Y"},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["message"] == "Validation failed"
    assert isinstance(body["error"]["details"], list)


def test_wrong_password_is_rejected(client):
    response = client.post(
        "/api/v1/auth/login", json={"email": "admin@test.edu", "password": "NotThePassword"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == 401


def test_admin_endpoint_rejects_student_and_guest(client, student_headers):
    payload = {
        "queue_length": 5,
        "active_counters": 2,
        "available_staff": 3,
        "recent_avg_service_time_sec": 45,
        "meal_period": "lunch",
    }
    guest = client.post("/api/v1/queue/observations", json=payload)
    assert guest.status_code == 401

    student = client.post("/api/v1/queue/observations", json=payload, headers=student_headers)
    assert student.status_code == 403
    assert "Administrator" in student.json()["error"]["message"]


def test_invalid_token_is_rejected(client):
    response = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert response.status_code == 401


def test_failed_login_is_audited(client, admin_headers):
    client.post("/api/v1/auth/login", json={"email": "admin@test.edu", "password": "wrong-one"})
    audit = client.get("/api/v1/audit", headers=admin_headers)
    assert audit.status_code == 200
    actions = [item["action"] for item in audit.json()["items"]]
    assert "auth.login_failed" in actions
