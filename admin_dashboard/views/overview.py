"""Overview: the decision first, then the day's numbers, then the forecast.

Layout follows the tray metaphor: the largest compartment holds the one figure an
administrator acts on (remaining wait, read against a physical scale), and every
other compartment is smaller. Nothing is decorated; the rules do the grouping.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from admin_dashboard.api_client import ApiClient
from admin_dashboard.components import ui


def _minutes(value) -> str | None:
    return f"{value} min" if value is not None else None


def render(client: ApiClient) -> None:
    include_demo = st.session_state.get("include_demo", True)
    summary = client.summary(include_demo=include_demo)

    queue = summary["queue"]
    today = summary["today"]
    data_source = summary.get("data_source") or {}
    model = queue.get("model") or {}
    visit = queue.get("recommended_visit")

    ui.hero(
        summary["canteen"]["name"],
        "Operations overview — queue, demand and waste for the current service.",
    )

    observed = queue.get("observed_at")
    age = summary.get("queue", {}).get("age_minutes")
    stale = queue.get("is_stale")
    demo_rows = data_source.get("demo_rows", 0)

    strip = [
        ("CanteenPulse", None),
        (f"Observation {age:.0f} min old" if age is not None else "No observation", ui.TOKENS["packed"] if stale else ui.TOKENS["quiet"]),
        ("Demo + real rows" if demo_rows else "Real rows only", ui.TOKENS["steady_ink"] if demo_rows else None),
    ]
    if model:
        label = "Baseline fallback" if model.get("is_fallback") else f"Model {model.get('name')} v{model.get('version')}"
        strip.append((label, ui.TOKENS["packed"] if model.get("is_fallback") else ui.TOKENS["quiet"]))
    strip.append((f"Updated {ui.timestamp(summary['generated_at'])}", None))
    ui.status_strip(*strip)

    # ---- the decision: wait figure against a scale -------------------------- #
    predicted = queue.get("predicted_wait_minutes")
    crowd = (queue.get("crowd_level") or "unknown").lower()
    crowd_colour = ui.CROWD_COLORS.get(crowd, ui.TOKENS["ink_soft"])

    decision_note = f"Crowd {crowd}."
    if visit:
        decision_note += (
            f" Quietest upcoming window {visit['day_label']} at {visit['time_label']}"
            f", about {visit['expected_wait_minutes']} min"
            + ("" if visit.get("reliable") else " (few samples)")
            + "."
        )

    ui.tray(
        ui.cell(
            "Remaining wait for a student joining now",
            _minutes(predicted),
            note=decision_note,
            span=6,
            decision=True,
            extra_html=ui.wait_scale(predicted, colour=crowd_colour),
        ),
        ui.cell("People in the queue", queue.get("queue_length"), span=3,
                note="Ahead of a new arrival"),
        ui.cell("Average wait today", _minutes(today.get("avg_wait_minutes")), span=3,
                note="Service start minus arrival"),
        ui.cell("Crowd level", crowd.title() if crowd != "unknown" else "—", span=3,
                accent=crowd_colour, note="Derived from the predicted wait"),
        ui.cell("Sold today", today.get("sales_portions"), span=3,
                note=f"Revenue ₹{today.get('sales_revenue', 0):,.0f}"),
        ui.cell("Waste today", f"{today['waste_pct']}%" if today.get("waste_pct") is not None else None,
                span=3, accent=ui.TOKENS["packed"], note="Discarded ÷ prepared"),
        ui.cell("Prepared today", today.get("prepared_portions"), span=3,
                note=f"Leftover {today.get('leftover_portions', 0)} portions kept, not counted as waste"),
    )

    ui.demo_banner(data_source)

    # ---- trend and the next meal ------------------------------------------- #
    left, right = st.columns([1.45, 1.0], gap="large")

    with left:
        st.subheader("Queue through the day")
        history = client.queue_history(days=2, include_demo=include_demo)
        if history["hourly"]:
            frame = pd.DataFrame(history["hourly"])
            figure = ui.base_figure("Mean and peak queue length by hour, last 2 days")
            figure.add_trace(
                go.Scatter(
                    x=frame["label"], y=frame["max_queue_length"], mode="lines",
                    name="Peak", line=dict(color=ui.TOKENS["rule"], width=1, dash="dot"),
                )
            )
            figure.add_trace(
                go.Scatter(
                    x=frame["label"], y=frame["avg_queue_length"], mode="lines+markers",
                    name="Mean", line=dict(color=ui.TOKENS["ink"], width=2),
                    marker=dict(size=4, color=ui.TOKENS["ink"]),
                )
            )
            figure.update_layout(yaxis_title="People", height=300)
            st.plotly_chart(figure, width="stretch")
        else:
            ui.empty_state("No queue history yet. Record observations from Queue management.")

        st.subheader("Today at a glance")
        ui.tray(
            ui.cell("Observations recorded", today.get("observations"), span=3),
            ui.cell("Service records", today.get("service_records"), span=3),
            ui.cell("Portions sold", today.get("sales_portions"), span=3),
            ui.cell("Discarded portions", today.get("discarded_portions"), span=3,
                    accent=ui.TOKENS["packed"]),
        )

    with right:
        st.subheader("Alerts")
        ui.alert_list(summary["alerts"])

        st.subheader("Next meal forecast")
        next_meal = summary["next_meal"]
        if next_meal["items"]:
            st.caption(
                f"{next_meal['meal_period'].title()} on {next_meal['date']}, "
                f"{next_meal['predicted_portions']} portions in total."
                + (" Baseline fallback." if next_meal["is_fallback"] else "")
            )
            frame = pd.DataFrame(next_meal["items"])[
                ["food_item_name", "predicted_portions", "recommended_prepare", "stockout_days_last_14"]
            ].rename(
                columns={
                    "food_item_name": "Item",
                    "predicted_portions": "Predicted",
                    "recommended_prepare": "Prepare",
                    "stockout_days_last_14": "Stock-outs, 14d",
                }
            )
            st.dataframe(frame, width="stretch", hide_index=True, height=250)
            st.caption("Recommendations are advisory. Preparation quantities are never changed automatically.")
        else:
            ui.empty_state("Add food items and sales history to receive a forecast.")
