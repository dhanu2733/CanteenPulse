"""End-to-end verification of a running CanteenPulse stack.

Checks the API directly, then executes the Streamlit dashboard for real with
``streamlit.testing.v1.AppTest``: signs in as the demo administrator and visits
every page, failing if any page raises an exception.

Prerequisites::

    # terminal 1
    cd backend && uvicorn app.main:app --port 8011
    # terminal 2 (once)
    python scripts/seed_demo.py
    # terminal 2
    python scripts/verify_integration.py --base-url http://127.0.0.1:8011
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
for path in (str(ROOT), str(ROOT / "backend")):
    if path not in sys.path:
        sys.path.insert(0, path)


def check_api(base_url: str, email: str, password: str) -> dict:
    print(f"--- API checks ({base_url}) ---")
    health = requests.get(f"{base_url}/api/v1/health/ready", timeout=20)
    health.raise_for_status()
    ready = health.json()
    print(f"ready={ready['status']} database={ready['database']} wait_fallback={ready['wait_model']['is_fallback']}")

    login = requests.post(f"{base_url}/api/v1/auth/login", json={"email": email, "password": password}, timeout=20)
    login.raise_for_status()
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    checks = {
        "queue current": requests.get(f"{base_url}/api/v1/queue/current", timeout=20),
        "dashboard summary": requests.get(f"{base_url}/api/v1/dashboard/summary", headers=headers, timeout=20),
        "menu": requests.get(f"{base_url}/api/v1/meals?meal_period=lunch", timeout=20),
        "queue history": requests.get(f"{base_url}/api/v1/queue/history?days=7", timeout=20),
        "waste analytics": requests.get(f"{base_url}/api/v1/waste/analytics?days=30", headers=headers, timeout=20),
        "descriptive stats": requests.get(f"{base_url}/api/v1/analytics/descriptive?dataset=waits", headers=headers, timeout=20),
        "inference": requests.get(f"{base_url}/api/v1/analytics/inference", headers=headers, timeout=20),
        "ml status": requests.get(f"{base_url}/api/v1/ml/status", timeout=20),
        "ml evaluation": requests.get(f"{base_url}/api/v1/ml/evaluation", headers=headers, timeout=20),
        "data quality": requests.get(f"{base_url}/api/v1/analytics/data-quality", headers=headers, timeout=20),
        "sales history": requests.get(f"{base_url}/api/v1/sales/history?days=14", headers=headers, timeout=20),
        "audit": requests.get(f"{base_url}/api/v1/audit", headers=headers, timeout=20),
    }
    failed = False
    for name, response in checks.items():
        status = "ok" if response.ok else f"FAILED {response.status_code}: {response.text[:200]}"
        new_failed = not response.ok
        failed = failed or new_failed
        print(f"  {name:<20} {status}")
    if failed:
        raise SystemExit("API checks failed")

    summary = checks["dashboard summary"].json()
    waste_today = summary["today"]["waste_pct"]
    waste_label = "n/a" if waste_today is None else f"{waste_today}%"
    print(
        f"  summary: queue={summary['queue']['queue_length']} crowd={summary['queue']['crowd_level']} "
        f"predicted={summary['queue']['predicted_wait_minutes']}min "
        f"waste_today={waste_label} demo_rows={summary['data_source']['demo_rows']}"
    )
    return {"token": token, "summary": summary}


def check_dashboard(base_url: str, email: str, password: str) -> None:
    os.environ["API_BASE_URL"] = base_url
    from streamlit.testing.v1 import AppTest

    print("--- dashboard checks (Streamlit AppTest) ---")
    app = AppTest.from_file(str(ROOT / "admin_dashboard" / "app.py"), default_timeout=120)
    app.run()
    if app.exception:
        raise SystemExit(f"Login screen raised: {app.exception}")
    print("  login screen rendered")

    login_inputs = app.text_input
    login_inputs[0].set_value(email)
    login_inputs[1].set_value(password)
    sign_in = next(button for button in app.button if button.label == "Sign in")
    sign_in.click().run()
    if app.exception:
        raise SystemExit(f"Login failed with: {app.exception}")
    try:
        token = app.session_state["token"]
    except KeyError:
        token = None
    if not token:
        raise SystemExit("Login did not produce a token — check the API URL and credentials.")
    print("  signed in as admin")

    # Streamlit removes the login widgets after authentication. Use a fresh
    # AppTest instance for page traversal so stale widget state cannot leak
    # into the authenticated run.
    authenticated = AppTest.from_file(str(ROOT / "admin_dashboard" / "app.py"), default_timeout=120)
    authenticated.session_state["token"] = token
    authenticated.session_state["user"] = app.session_state["user"]
    authenticated.session_state["base_url"] = base_url
    authenticated.run()
    if authenticated.exception:
        raise SystemExit(f"Authenticated dashboard raised: {authenticated.exception}")

    pages = authenticated.sidebar.radio[0].options
    for page in pages:
        authenticated.sidebar.radio[0].set_value(page)
        authenticated.run()
        if authenticated.exception:
            raise SystemExit(f"Page '{page}' raised: {authenticated.exception}")
        print(f"  page ok: {page}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify the CanteenPulse API and dashboard")
    parser.add_argument("--base-url", default=os.getenv("API_BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--email", default="admin@campus.edu")
    parser.add_argument("--password", default="Admin@12345")
    args = parser.parse_args()

    check_api(args.base_url, args.email, args.password)
    check_dashboard(args.base_url, args.email, args.password)
    print("\nAll integration checks passed.")


if __name__ == "__main__":
    main()
