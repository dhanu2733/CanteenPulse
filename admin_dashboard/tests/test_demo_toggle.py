"""Regression tests: every dashboard page forwards the demo-data toggle.

The sidebar toggle in ``admin_dashboard/app.py`` stores its value under the
``include_demo`` session-state key.  Each page is responsible for reading that
key and passing it to every analytics call.  A page that forgot to do so would
silently mix demo rows into "real data only" views, which is exactly the bug
class these tests guard against.

The pages are rendered headlessly with Streamlit's ``AppTest`` and a recording
stand-in for ``ApiClient``, so no backend needs to be running.
"""

from __future__ import annotations

import pytest
from streamlit.testing.v1 import AppTest

# Analytics methods that take an ``include_demo`` flag.
DEMO_AWARE = {
    "summary",
    "current_queue",
    "queue_history",
    "queue_stats",
    "best_times",
    "sales_history",
    "waste_analytics",
    "demand_history",
    "ml_evaluation",
    "descriptive",
    "correlation",
    "inference",
    "data_quality",
    "patterns",
    "predict_demand",
}

# The demo-aware calls each page must make when it renders.
EXPECTED_CALLS = {
    "overview": {"summary", "queue_history"},
    "queue": {"current_queue", "queue_history", "queue_stats"},
    "meals": {"sales_history"},
    "demand": {"demand_history"},
    "waste": {"waste_analytics"},
    "ml": {"ml_evaluation"},
    "statistics": {"descriptive", "correlation", "inference", "data_quality"},
    "data": {"data_quality"},
}


def _render_page_script() -> None:
    """Entry point executed by AppTest; page and client come from session state."""
    import streamlit as st

    from admin_dashboard.views import (
        data,
        demand,
        meals,
        ml,
        overview,
        queue,
        statistics,
        waste,
    )

    views = {
        "overview": overview,
        "queue": queue,
        "meals": meals,
        "demand": demand,
        "waste": waste,
        "ml": ml,
        "statistics": statistics,
        "data": data,
    }
    views[st.session_state["_page"]].render(st.session_state["_client"])


class RecordingClient:
    """Minimal ApiClient stand-in that records how each method was called.

    Return values are intentionally empty-ish: the tests only care about the
    calls a page makes while rendering, not about the rendered output.
    """

    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    def _record(self, name: str, include_demo: object = None) -> None:
        self.calls.append((name, include_demo))

    def demo_calls(self) -> list[tuple[str, object]]:
        return [(name, flag) for name, flag in self.calls if name in DEMO_AWARE]

    # --- demo-aware endpoints ------------------------------------------------
    def summary(self, include_demo: bool = True) -> dict:
        self._record("summary", include_demo)
        return {
            "canteen": {"name": "Test Canteen"},
            "generated_at": "2026-01-01T00:00:00+00:00",
            "data_source": {},
            "queue": {
                "queue_length": None,
                "crowd_level": None,
                "predicted_wait_minutes": None,
                "observed_at": None,
                "is_stale": False,
                "model": {"name": "baseline", "version": "1", "is_fallback": True},
                "recommended_visit": None,
            },
            "today": {
                "avg_wait_minutes": None,
                "sales_portions": 0,
                "sales_revenue": 0.0,
                "waste_pct": None,
                "observations": 0,
                "service_records": 0,
                "prepared_portions": 0,
                "leftover_portions": 0,
                "discarded_portions": 0,
            },
            "alerts": [],
            "next_meal": {
                "meal_period": "lunch",
                "date": "2026-01-01",
                "model_version": "1",
                "is_fallback": True,
                "items": [],
                "predicted_portions": 0,
            },
        }

    def current_queue(self, include_demo: bool = True) -> dict:
        self._record("current_queue", include_demo)
        return {
            "observation": None,
            "prediction": None,
            "crowd_level": None,
            "label_rule": "rule",
            "source_notice": "No observations yet.",
            "age_minutes": None,
            "is_stale": False,
            "stale_after_minutes": 30,
        }

    def queue_history(self, days: int = 7, include_demo: bool = True) -> dict:
        self._record("queue_history", include_demo)
        return {"hourly": [], "daily": []}

    def queue_stats(self, days: int = 30, include_demo: bool = True) -> dict:
        self._record("queue_stats", include_demo)
        return {"waiting_time_minutes": {"n": 0}, "distribution": [], "by_meal_period": []}

    def best_times(self, days: int = 14, include_demo: bool = True) -> dict:
        self._record("best_times", include_demo)
        return {"recommendations": []}

    def sales_history(self, days: int = 7, include_demo: bool = True) -> dict:
        self._record("sales_history", include_demo)
        return {"rows": []}

    def waste_analytics(self, days: int = 30, include_demo: bool = True) -> dict:
        self._record("waste_analytics", include_demo)
        return {"totals": {"quantity_prepared": 0}}

    def demand_history(self, days: int = 14, include_demo: bool = True) -> dict:
        self._record("demand_history", include_demo)
        return {"daily": [], "rows": [], "forecasts": [], "definition": "definition"}

    def ml_evaluation(self, include_demo: bool = True) -> dict:
        self._record("ml_evaluation", include_demo)
        return {
            "wait_model": {"metrics": {}, "status": {"note": "No metrics yet."}},
            "crowd_classification": {"status": "insufficient", "message": "Not enough labels."},
            "operating_patterns": {"status": "insufficient", "message": "Not enough profiles."},
            "limitations": {},
        }

    def descriptive(self, dataset: str = "waits", include_demo: bool = True) -> dict:
        self._record("descriptive", include_demo)
        return {"stats": {"n": 0, "note": "No data."}, "unit": "", "source": "", "population": ""}

    def correlation(self, include_demo: bool = True) -> dict:
        self._record("correlation", include_demo)
        return {"matrix": None, "note": "Not enough observations."}

    def inference(self, include_demo: bool = True) -> dict:
        self._record("inference", include_demo)
        return {"h0": "H0", "h1": "H1", "status": "insufficient", "message": "Not enough data."}

    def data_quality(self, include_demo: bool = True) -> dict:
        self._record("data_quality", include_demo)
        return {
            "status": "ok",
            "population": "real rows only",
            "datasets": {},
            "issues": [],
            "checks_run": [],
        }

    def patterns(self, days: int = 30, include_demo: bool = True) -> dict:
        self._record("patterns", include_demo)
        return {"status": "insufficient", "message": "Not enough data."}

    def predict_demand(self, target_date: str, meal_period: str, include_demo: bool = True) -> dict:
        self._record("predict_demand", include_demo)
        return {"items": []}

    # --- non-filtered endpoints ---------------------------------------------
    def meals(self, available_only: bool = True) -> list:
        self._record("meals")
        return []

    def ml_status(self) -> dict:
        self._record("ml_status")
        return {
            "wait_model": {
                "model_name": "baseline",
                "model_version": "1",
                "is_fallback": True,
                "note": "",
                "labelled_observations_available": 0,
                "min_training_samples": 30,
            },
            "demand_model": {"available": False, "model_version": "1"},
            "artifacts": [],
            "rules": {},
        }

    def training_runs(self, limit: int = 25) -> dict:
        self._record("training_runs")
        return {
            "schedule": {"enabled": False, "interval_hours": 24, "next_run_at": None},
            "items": [],
        }

    def predictions(self, limit: int = 50) -> dict:
        self._record("predictions")
        return {"items": []}

    def template_csv(self, kind: str) -> bytes:
        self._record("template_csv")
        return b"template"


@pytest.mark.parametrize("page", sorted(EXPECTED_CALLS))
def test_page_forwards_demo_toggle(page: str) -> None:
    """Each page must pass the current toggle value to every analytics call."""
    for include_demo in (True, False):
        client = RecordingClient()
        app = AppTest.from_function(_render_page_script, default_timeout=60)
        app.session_state["_page"] = page
        app.session_state["_client"] = client
        app.session_state["include_demo"] = include_demo
        app.run()

        assert not app.exception, [str(item.value) for item in app.exception]

        demo_calls = client.demo_calls()
        called = {name for name, _ in demo_calls}
        assert called == EXPECTED_CALLS[page], (
            f"{page} page called {sorted(called)}; expected {sorted(EXPECTED_CALLS[page])}"
        )
        wrong = [(name, flag) for name, flag in demo_calls if flag is not include_demo]
        assert not wrong, (
            f"{page} page did not forward include_demo={include_demo}: {wrong}"
        )


@pytest.mark.parametrize("page", sorted(EXPECTED_CALLS))
def test_page_toggle_defaults_to_true(page: str) -> None:
    """Without an explicit toggle value, pages keep including demo rows."""
    client = RecordingClient()
    app = AppTest.from_function(_render_page_script, default_timeout=60)
    app.session_state["_page"] = page
    app.session_state["_client"] = client
    app.run()

    assert not app.exception, [str(item.value) for item in app.exception]
    assert client.demo_calls(), f"{page} page made no demo-aware API calls"
    assert all(flag is True for _, flag in client.demo_calls())
