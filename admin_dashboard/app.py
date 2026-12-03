"""CanteenPulse — web application (Administrator Console & Student Portal).

Run from the repository root::

    streamlit run admin_dashboard/app.py

The web app is a pure HTTP client of the FastAPI backend: it never opens the
database directly. Both administrators and students can sign in:
- Administrator (demo: ``admin@campus.edu`` / ``Admin@12345``) → 8-page operations console
- Student (demo: ``student@campus.edu`` / ``Student@12345``) → live queue, best times, menu & trends
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for path in (str(PROJECT_ROOT), str(PROJECT_ROOT / "backend")):
    if path not in sys.path:
        sys.path.insert(0, path)

import streamlit as st  # noqa: E402

from admin_dashboard import api_client  # noqa: E402
from admin_dashboard.components import ui  # noqa: E402
from admin_dashboard.views import data as data_view  # noqa: E402
from admin_dashboard.views import demand as demand_view  # noqa: E402
from admin_dashboard.views import meals as meals_view  # noqa: E402
from admin_dashboard.views import ml as ml_view  # noqa: E402
from admin_dashboard.views import overview as overview_view  # noqa: E402
from admin_dashboard.views import queue as queue_view  # noqa: E402
from admin_dashboard.views import statistics as statistics_view  # noqa: E402
from admin_dashboard.views import student_portal as student_portal_view  # noqa: E402
from admin_dashboard.views import waste as waste_view  # noqa: E402

PAGES = {
    "Dashboard Overview": overview_view.render,
    "Queue Management": queue_view.render,
    "Meal Management": meals_view.render,
    "Demand Forecasting": demand_view.render,
    "Food Waste Analytics": waste_view.render,
    "Machine Learning Analytics": ml_view.render,
    "Statistical Reports": statistics_view.render,
    "Data Management": data_view.render,
}

st.set_page_config(
    page_title="CanteenPulse",
    layout="wide",
    initial_sidebar_state="expanded",
)
ui.apply_theme()


def _session_client() -> api_client.ApiClient:
    return api_client.ApiClient(
        base_url=st.session_state.get("base_url", api_client.DEFAULT_BASE_URL),
        token=st.session_state.get("token"),
    )


def render_login() -> None:
    st.session_state.setdefault("base_url", api_client.DEFAULT_BASE_URL)
    ui.hero(
        "CanteenPulse",
        "Predictive campus canteen intelligence — queue-time forecasting, meal demand prediction and food-waste reduction.",
    )
    ui.status_strip(
        ("CanteenPulse Web", None),
        (f"API {st.session_state['base_url']}", None),
        ("Admin Console & Student Portal", ui.TOKENS["quiet"]),
    )

    left, right = st.columns([1.05, 0.95], gap="large")

    with left:
        signin_tab, register_tab = st.tabs(["Sign in", "Create account"])

        with signin_tab:
            with st.form("login_form"):
                email = st.text_input("Email", placeholder="admin@campus.edu or student@campus.edu", key="login_email")
                password = st.text_input("Password", type="password", placeholder="Enter password", key="login_password")
                submitted = st.form_submit_button("Sign in", type="primary", width="stretch")

            if submitted:
                client = api_client.ApiClient(base_url=st.session_state.get("base_url"))
                try:
                    payload = client.login(email, password)
                except api_client.ApiError as exc:
                    st.error(str(exc))
                else:
                    st.session_state["token"] = payload["access_token"]
                    st.session_state["user"] = payload["user"]
                    st.rerun()

        with register_tab:
            with st.form("register_form"):
                st.caption("Create a new student or administrator account.")
                new_email = st.text_input("Email", placeholder="name@campus.edu", key="register_email")
                new_name = st.text_input("Full name", placeholder="Asha Rao", key="register_name")
                new_password = st.text_input("Password (min 8 chars)", type="password", key="register_password")
                role = st.selectbox("Role", ["student", "admin"], key="register_role")
                registered = st.form_submit_button("Create account", type="primary", width="stretch")

            if registered:
                client = api_client.ApiClient(base_url=st.session_state.get("base_url"))
                try:
                    client.register(new_email, new_password, new_name, role)
                except api_client.ApiError as exc:
                    st.error(str(exc))
                else:
                    st.success("Account created. Switch to the Sign in tab to enter.")

    with right:
        st.subheader("Demo accounts")
        ui.tray(
            ui.cell(
                "Administrator console",
                "admin@campus.edu",
                note="Password: Admin@12345 · Full queue, meal, demand, waste, ML, statistics & CSV tools",
                span=12,
                accent=ui.TOKENS["ink"],
            ),
            ui.cell(
                "Student web portal",
                "student@campus.edu",
                note="Password: Student@12345 · Live wait time, crowd status, best visiting times, menu & trends",
                span=12,
                accent=ui.TOKENS["quiet"],
            ),
        )

        with st.expander("API connection settings", expanded=False):
            st.session_state["base_url"] = st.text_input(
                "Backend base URL",
                value=st.session_state["base_url"],
                key="base_url_input",
                help="Use the API host reachable from this machine, e.g. http://127.0.0.1:8000.",
            )
            if st.button("Test connection", key="test_connection", width="stretch"):
                try:
                    health = api_client.ApiClient(base_url=st.session_state["base_url"]).get("/health/ready")
                    st.success(
                        f"Connected · database={health.get('database')} · "
                        f"wait model fallback={health.get('wait_model', {}).get('is_fallback')}"
                    )
                except api_client.ApiError as exc:
                    st.error(str(exc))


def render_sidebar(is_admin: bool = True) -> str:
    user = st.session_state.get("user", {})
    with st.sidebar:
        st.html(
            "<div style='font-family:Archivo,Segoe UI,sans-serif;font-stretch:120%;"
            "font-weight:700;font-size:1.3rem;letter-spacing:-.01em;color:#191E1B'>CanteenPulse</div>"
            f"<div style='color:#5A6459;font-size:.82rem;margin-top:2px'>"
            f"{'Operations Console' if is_admin else 'Student Web Portal'}</div>"
            "<hr style='border:none;border-top:1px solid #C3C9C2;margin:12px 0'>"
        )
        role_label = "Administrator" if is_admin else "Student"
        role_color = ui.TOKENS["ink"] if is_admin else ui.TOKENS["quiet"]
        st.markdown(f"**{user.get('full_name', role_label)}**")
        st.html(
            f"<div style='margin:2px 0 10px;display:flex;gap:8px;align-items:center;flex-wrap:wrap'>"
            f"{ui.chip(role_label, role_color)}"
            f"<span style='font-size:.78rem;color:#5A6459'>{ui._esc(user.get('email', ''))}</span>"
            f"</div>"
        )

        if is_admin:
            page = st.radio("Navigation", list(PAGES), key="nav_page", label_visibility="collapsed")
        else:
            page = st.radio("Navigation", ["Student Portal"], key="nav_page", label_visibility="collapsed")

        st.markdown("---")
        st.toggle(
            "Include DEMO DATA in analytics",
            value=st.session_state.get("include_demo", True),
            key="include_demo",
        )
        col_refresh, col_logout = st.columns(2)
        with col_refresh:
            if st.button("Refresh", width="stretch", key="refresh"):
                st.cache_data.clear()
                st.rerun()
        with col_logout:
            if st.button("Sign out", width="stretch", key="logout"):
                for key in ("token", "user"):
                    st.session_state.pop(key, None)
                st.cache_data.clear()
                st.rerun()
        st.caption(f"API: {st.session_state.get('base_url')}")
        st.caption("Queue observations are entered by staff; never presented as live sensors.")
    return page


def main() -> None:
    if not st.session_state.get("token"):
        render_login()
        return

    user = st.session_state.get("user", {})
    is_admin = user.get("role") == "admin"
    page = render_sidebar(is_admin=is_admin)

    client = _session_client()
    try:
        if is_admin:
            PAGES[page](client)
        else:
            student_portal_view.render(client)
    except api_client.ApiError as exc:
        if exc.status_code in (401, 403):
            st.error("Your session expired or lacks permission. Please sign in again.")
            st.session_state.pop("token", None)
            st.session_state.pop("user", None)
            if st.button("Back to sign in", key="reauth"):
                st.rerun()
        else:
            st.error(f"API error: {exc.message}")
            if exc.details:
                with st.expander("Error details"):
                    st.json(exc.details)


main()
