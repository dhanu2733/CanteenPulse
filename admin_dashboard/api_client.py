"""Thin HTTP client for the CanteenPulse API.

The dashboard talks to FastAPI over HTTP only — it never imports the ORM, the
models or the database URL. Every failure surfaces as ``ApiError`` with the
message the API returned.

Base URL: the ``API_BASE_URL`` environment variable (default
``http://127.0.0.1:8000``). Edit it on the login screen when the API runs on
another machine.
"""

from __future__ import annotations

import os
from typing import Any

import requests

DEFAULT_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
TIMEOUT_SECONDS = 20


class ApiError(RuntimeError):
    """Raised for transport failures and non-2xx API responses."""

    def __init__(self, message: str, status_code: int | None = None, details: Any | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.details = details


class ApiClient:
    def __init__(self, base_url: str | None = None, token: str | None = None):
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.token = token

    # ------------------------------------------------------------------ #
    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = f"{self.base_url}/api/v1{path}"
        try:
            response = requests.request(
                method, url, headers=self._headers(), timeout=TIMEOUT_SECONDS, **kwargs
            )
        except requests.RequestException as exc:
            raise ApiError(
                f"Cannot reach the CanteenPulse API at {self.base_url}. "
                f"Start it with 'uvicorn app.main:app' inside backend/. ({exc})"
            ) from exc

        if response.status_code == 204:
            return None

        try:
            payload = response.json()
        except ValueError:
            payload = response.text

        if not response.ok:
            error = payload.get("error") if isinstance(payload, dict) else None
            message = error.get("message") if isinstance(error, dict) else f"HTTP {response.status_code}"
            details = error.get("details") if isinstance(error, dict) else payload
            raise ApiError(message or f"HTTP {response.status_code}", response.status_code, details)
        return payload

    def get(self, path: str, **params: Any) -> Any:
        clean = {key: value for key, value in params.items() if value is not None}
        return self.request("GET", path, params=clean)

    def post(self, path: str, json: Any | None = None, **kwargs: Any) -> Any:
        return self.request("POST", path, json=json, **kwargs)

    def put(self, path: str, json: Any | None = None) -> Any:
        return self.request("PUT", path, json=json)

    def delete(self, path: str) -> Any:
        return self.request("DELETE", path)

    # ------------------------------------------------------------------ #
    # auth
    def login(self, email: str, password: str) -> dict:
        return self.post("/auth/login", json={"email": email, "password": password})

    def register(self, email: str, password: str, full_name: str, role: str = "student") -> dict:
        return self.post(
            "/auth/register",
            json={"email": email, "password": password, "full_name": full_name, "role": role},
        )

    def me(self) -> dict:
        return self.get("/auth/me")

    # ------------------------------------------------------------------ #
    # reads
    def summary(self, include_demo: bool = True) -> dict:
        return self.get("/dashboard/summary", include_demo=include_demo)

    def current_queue(self, include_demo: bool = True) -> dict:
        return self.get("/queue/current", include_demo=include_demo)

    def queue_history(self, days: int = 7, include_demo: bool = True) -> dict:
        return self.get("/queue/history", days=days, include_demo=include_demo)

    def queue_stats(self, days: int = 30, include_demo: bool = True) -> dict:
        return self.get("/queue/stats", days=days, include_demo=include_demo)

    def best_times(self, limit: int = 5, include_demo: bool = True) -> dict:
        return self.get("/queue/best-times", limit=limit, include_demo=include_demo)

    def meals(self, meal_period: str | None = None, available_only: bool = False) -> list:
        return self.get("/meals", meal_period=meal_period, available_only=available_only)

    def sales_history(self, days: int = 14, include_demo: bool = True) -> dict:
        return self.get("/sales/history", days=days, include_demo=include_demo)

    def waste_analytics(self, days: int = 30, include_demo: bool = True) -> dict:
        return self.get("/waste/analytics", days=days, include_demo=include_demo)

    def demand_history(self, days: int = 14, include_demo: bool = True) -> dict:
        return self.get("/demand/history", days=days, include_demo=include_demo)

    def ml_status(self) -> dict:
        return self.get("/ml/status")

    def ml_evaluation(self, include_demo: bool = True) -> dict:
        return self.get("/ml/evaluation", include_demo=include_demo)

    def predictions(self, limit: int = 50) -> dict:
        return self.get("/ml/predictions", limit=limit)

    def descriptive(self, dataset: str, include_demo: bool = True) -> dict:
        return self.get("/analytics/descriptive", dataset=dataset, include_demo=include_demo)

    def correlation(self, include_demo: bool = True) -> dict:
        return self.get("/analytics/correlation", include_demo=include_demo)

    def inference(self, include_demo: bool = True) -> dict:
        return self.get("/analytics/inference", include_demo=include_demo)

    def data_quality(self, include_demo: bool = True) -> dict:
        return self.get("/analytics/data-quality", include_demo=include_demo)

    def patterns(self, include_demo: bool = True) -> dict:
        return self.get("/analytics/patterns", include_demo=include_demo)

    def audit(self, limit: int = 50) -> dict:
        return self.get("/audit", limit=limit)

    # ------------------------------------------------------------------ #
    # writes
    def create_observation(self, payload: dict) -> dict:
        return self.post("/queue/observations", json=payload)

    def predict(self, payload: dict) -> dict:
        return self.post("/queue/predict", json=payload)

    def create_service_record(self, payload: dict) -> dict:
        return self.post("/queue/service-records", json=payload)

    def create_meal(self, payload: dict) -> dict:
        return self.post("/meals", json=payload)

    def update_meal(self, meal_id: int, payload: dict) -> dict:
        return self.put(f"/meals/{meal_id}", json=payload)

    def record_preparation(self, payload: dict) -> dict:
        return self.post("/preparation", json=payload)

    def record_sale(self, payload: dict) -> dict:
        return self.post("/sales", json=payload)

    def record_waste(self, payload: dict) -> dict:
        return self.post("/waste", json=payload)

    def predict_demand(self, target_date: str, meal_period: str, include_demo: bool = True) -> dict:
        return self.post(
            "/demand/predict",
            json={
                "canteen_id": 1,
                "date": target_date,
                "meal_period": meal_period,
                "include_demo": include_demo,
            },
        )

    def train(self, model: str = "all") -> dict:
        return self.post(f"/ml/train?model={model}")

    def retrain(self) -> dict:
        """Run the wait-model retraining once and record it in the run log."""
        return self.post("/ml/retrain")

    def training_runs(self, limit: int = 25) -> dict:
        return self.get("/ml/training-runs", limit=limit)

    def import_csv(self, kind: str, filename: str, content: bytes, dry_run: bool, is_demo: bool) -> dict:
        return self.post(
            f"/data/import?kind={kind}&dry_run={str(dry_run).lower()}&is_demo={str(is_demo).lower()}",
            files={"file": (filename, content, "text/csv")},
        )

    def export_csv(self, kind: str, include_demo: bool) -> bytes:
        url = f"{self.base_url}/api/v1/data/export/{kind}?include_demo={str(include_demo).lower()}"
        try:
            response = requests.get(url, headers=self._headers(), timeout=TIMEOUT_SECONDS)
        except requests.RequestException as exc:
            raise ApiError(f"Cannot reach the API: {exc}") from exc
        if not response.ok:
            raise ApiError(f"Export failed with HTTP {response.status_code}", response.status_code)
        return response.content

    def template_csv(self, kind: str) -> bytes:
        return self._download(f"/data/templates/{kind}")

    def _download(self, path: str) -> bytes:
        url = f"{self.base_url}/api/v1{path}"
        try:
            response = requests.get(url, headers=self._headers(), timeout=TIMEOUT_SECONDS)
        except requests.RequestException as exc:
            raise ApiError(f"Cannot reach the API: {exc}") from exc
        if not response.ok:
            raise ApiError(f"Download failed with HTTP {response.status_code}", response.status_code)
        return response.content

    def delete_demo(self) -> dict:
        return self.delete("/data/demo")
