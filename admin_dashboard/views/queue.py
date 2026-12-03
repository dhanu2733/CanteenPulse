"""Queue management: record conditions, preview estimates, inspect trends."""

from __future__ import annotations

from datetime import datetime, time, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from admin_dashboard.api_client import ApiClient, ApiError
from admin_dashboard.components import ui

MEAL_PERIODS = ["breakfast", "lunch", "snack", "dinner"]


def _to_utc(date_value, time_value) -> str:
    local = datetime.combine(date_value, time_value).astimezone()
    return local.astimezone(timezone.utc).isoformat()


def render(client: ApiClient) -> None:
    ui.page_title(
        "Queue management",
        "Conditions are entered by canteen staff. The API records the source so manual entries are never "
        "presented as sensor readings.",
    )

    include_demo = st.session_state.get("include_demo", True)
    status = client.current_queue(include_demo=include_demo)
    ui.freshness(status)

    left, right = st.columns([0.95, 1.05], gap="large")

    with left:
        st.subheader("Record a queue observation")
        with st.form("observation_form"):
            queue_length = st.number_input("People waiting ahead", min_value=0, max_value=500, value=12, step=1)
            counters = st.number_input("Active counters", min_value=1, max_value=20, value=3, step=1)
            staff = st.number_input("Available staff", min_value=0, max_value=50, value=4, step=1)
            service_time = st.number_input(
                "Recent average service time (seconds)", min_value=1.0, max_value=900.0, value=45.0, step=1.0
            )
            complexity = st.selectbox("Order complexity", ["simple", "mixed", "complex"], index=1)
            period = st.selectbox("Meal period", MEAL_PERIODS, index=1)
            measured = st.number_input(
                "Measured remaining wait (minutes, optional)",
                min_value=0.0,
                max_value=180.0,
                value=0.0,
                step=0.5,
                help="Only fill this when you actually measured how long the tail of the queue waited. "
                "It becomes the training label for remaining-wait prediction.",
            )
            notes = st.text_input("Notes", placeholder="e.g. Friday lunch rush, one counter closed")
            submitted = st.form_submit_button("Submit observation", type="primary", width="stretch")

        if submitted:
            payload = {
                "canteen_id": 1,
                "queue_length": int(queue_length),
                "active_counters": int(counters),
                "available_staff": int(staff),
                "recent_avg_service_time_sec": float(service_time),
                "order_complexity": complexity,
                "meal_period": period,
                "source": "manual",
                "notes": notes or None,
            }
            if measured > 0:
                payload["remaining_wait_minutes"] = float(measured)
            try:
                created = client.create_observation(payload)
            except ApiError as exc:
                st.error(f"Could not save the observation: {exc.message}")
                if exc.details:
                    st.json(exc.details)
            else:
                st.success(f"Observation #{created['id']} stored at {created['observed_at']}.")
                st.cache_data.clear()

        st.subheader("Preview an estimate")
        st.caption("Calls POST /queue/predict without storing an observation.")
        if st.button("Estimate wait for these conditions", key="preview_estimate"):
            try:
                prediction = client.predict(
                    {
                        "canteen_id": 1,
                        "queue_length": int(queue_length),
                        "active_counters": int(counters),
                        "available_staff": int(staff),
                        "recent_avg_service_time_sec": float(service_time),
                        "order_complexity": complexity,
                        "meal_period": period,
                    }
                )
            except ApiError as exc:
                st.error(exc.message)
            else:
                st.metric("Estimated remaining wait", f"{prediction['estimated_remaining_wait_minutes']} min")
                st.caption(
                    f"{prediction['model_name']} · v{prediction['model_version']} · "
                    f"80% band {prediction['confidence_lower_seconds']}–{prediction['confidence_upper_seconds']} s · "
                    f"crowd: {prediction['crowd_level']}"
                    + (" · baseline fallback" if prediction["is_fallback"] else "")
                )

        st.subheader("Record a service event")
        with st.form("service_form"):
            date_value = st.date_input("Service date", key="service_date")
            arrived_time = st.time_input("Arrival time", value=time(12, 30), key="service_arrived")
            start_offset = st.number_input("Minutes until service started", min_value=0.0, max_value=240.0, value=6.0)
            service_duration = st.number_input("Service duration (minutes)", min_value=0.5, max_value=30.0, value=2.0)
            order_size = st.number_input("Order size (items)", min_value=1, max_value=20, value=2)
            period_service = st.selectbox("Meal period", MEAL_PERIODS, index=1, key="service_period")
            counter = st.text_input("Counter", value="C1")
            phase = st.selectbox(
                "Operational phase",
                ["unspecified", "before", "after"],
                help="Tag 'before'/'after' around an operational change so the hypothesis test can compare groups.",
            )
            submitted_service = st.form_submit_button("Submit service record", width="stretch")

        if submitted_service:
            arrived = datetime.combine(date_value, arrived_time).astimezone()
            started = arrived + pd.Timedelta(minutes=float(start_offset))
            completed = started + pd.Timedelta(minutes=float(service_duration))
            payload = {
                "canteen_id": 1,
                "arrived_at": arrived.astimezone(timezone.utc).isoformat(),
                "service_start_at": started.astimezone(timezone.utc).isoformat(),
                "service_completed_at": completed.astimezone(timezone.utc).isoformat(),
                "order_size": int(order_size),
                "meal_period": period_service,
                "counter_id": counter,
                "operational_phase": None if phase == "unspecified" else phase,
            }
            try:
                record = client.create_service_record(payload)
            except ApiError as exc:
                st.error(f"Could not save the service record: {exc.message}")
                if exc.details:
                    st.json(exc.details)
            else:
                waited = (started - arrived).total_seconds() / 60
                st.success(f"Service record #{record['id']} stored · waited {waited:.1f} min.")
                st.cache_data.clear()

    with right:
        st.subheader("Current conditions")
        if status["observation"]:
            observation = status["observation"]
            ui.metric_row(
                [
                    ("Queue", observation["queue_length"], None),
                    ("Counters", observation["active_counters"], None),
                    ("Staff", observation["available_staff"], None),
                ]
            )
            prediction = status["prediction"] or {}
            st.markdown(
                f"Predicted remaining wait **{prediction.get('estimated_remaining_wait_minutes', '—')} min** · "
                f"crowd **{(status.get('crowd_level') or '—').title()}**"
            )
            st.caption(f"Rule: {status['label_rule']}")
            st.caption(status["source_notice"])
        else:
            ui.empty_state(status["source_notice"])

        st.subheader("Queue trend")
        days = st.slider("History window (days)", 1, 30, 7, key="queue_days")
        history = client.queue_history(days=days, include_demo=include_demo)
        if history["hourly"]:
            frame = pd.DataFrame(history["hourly"])
            figure = ui.base_figure("Average measured remaining wait by hour")
            figure.add_trace(
                go.Bar(
                    x=frame["label"],
                    y=frame["avg_remaining_wait_minutes"],
                    name="Measured remaining wait (min)",
                    marker_color=ui.PALETTE["violet"],
                )
            )
            figure.update_layout(yaxis_title="Minutes")
            st.plotly_chart(figure, width="stretch")

            daily = pd.DataFrame(history["daily"])
            figure2 = ui.base_figure("Daily observations and peak queue")
            figure2.add_trace(go.Bar(x=daily["date"], y=daily["max_queue_length"], name="Peak queue", marker_color=ui.PALETTE["primary"]))
            figure2.add_trace(
                go.Scatter(
                    x=daily["date"],
                    y=daily["observations"],
                    name="Observations",
                    yaxis="y2",
                    line=dict(color=ui.PALETTE["amber"], width=2),
                )
            )
            figure2.update_layout(yaxis2=dict(overlaying="y", side="right", showgrid=False))
            st.plotly_chart(figure2, width="stretch")
        else:
            ui.empty_state("No observations in this window.")

        st.subheader("Waiting-time statistics")
        stats = client.queue_stats(days=max(days, 7), include_demo=include_demo)
        waiting = stats["waiting_time_minutes"]
        if waiting.get("n"):
            ui.metric_row(
                [
                    ("Samples", waiting["n"], None),
                    ("Mean", f"{waiting['mean']:.1f} min", None),
                    ("Median", f"{waiting['median']:.1f} min", None),
                    ("p90", f"{waiting['p90']:.1f} min" if waiting.get("p90") is not None else None, None),
                ]
            )
            if stats["distribution"]:
                distribution = pd.DataFrame(stats["distribution"])
                distribution["range"] = distribution.apply(
                    lambda row: f"{row['from_minutes']:.1f}–{row['to_minutes']:.1f}", axis=1
                )
                figure3 = ui.base_figure("Waiting-time distribution (minutes)")
                figure3.add_trace(go.Bar(x=distribution["range"], y=distribution["count"], marker_color=ui.PALETTE["green"]))
                st.plotly_chart(figure3, width="stretch")
            ui.dataframe(stats["by_meal_period"])
        else:
            ui.empty_state("No service records yet — the statistics need arrival/service timestamps.")
