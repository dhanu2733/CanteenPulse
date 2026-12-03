"""Shared pytest fixtures.

Environment variables are set before ``app`` is imported so the test run never
touches the development database or the real model artefacts.
"""

from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
TEST_DB = BACKEND_DIR / "tests" / ".test_canteen.db"
ARTIFACT_DIR = BACKEND_DIR / "tests" / ".artifacts"

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["MODEL_DIR"] = str(ARTIFACT_DIR)
os.environ["JWT_SECRET"] = "test-only-secret-not-for-production-use"
os.environ["ALLOW_OPEN_ADMIN_REGISTRATION"] = "true"
os.environ["MIN_TRAINING_SAMPLES"] = "30"
os.environ["DEMO_MODE"] = "true"
# Tests never start the background retraining scheduler; they drive runs explicitly.
os.environ["RETRAIN_ENABLED"] = "false"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Canteen, FoodItem, User  # noqa: E402
from app.services import ml_service  # noqa: E402

ADMIN_EMAIL = "admin@test.edu"
ADMIN_PASSWORD = "Admin@12345"
STUDENT_EMAIL = "student@test.edu"
STUDENT_PASSWORD = "Student@12345"


@pytest.fixture(autouse=True)
def fresh_state():
    """Rebuild the schema and clear model artefacts for every test."""
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    for path in ARTIFACT_DIR.glob("*"):
        path.unlink()
    ml_service._CACHE.clear()

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        db.add(Canteen(id=1, name="Test Canteen", location="Block A"))
        db.add(
            User(
                email=ADMIN_EMAIL,
                hashed_password=hash_password(ADMIN_PASSWORD),
                full_name="Test Admin",
                role="admin",
            )
        )
        db.add(
            User(
                email=STUDENT_EMAIL,
                hashed_password=hash_password(STUDENT_PASSWORD),
                full_name="Test Student",
                role="student",
            )
        )
        db.commit()
    finally:
        db.close()

    yield

    ml_service._CACHE.clear()
    for path in ARTIFACT_DIR.glob("*"):
        path.unlink()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def admin_headers(client) -> dict[str, str]:
    return _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)


@pytest.fixture
def student_headers(client) -> dict[str, str]:
    return _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)


@pytest.fixture
def food_item(db) -> FoodItem:
    item = FoodItem(canteen_id=1, name="Veg Biryani", category="main", price=70.0, is_vegetarian=True)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item
