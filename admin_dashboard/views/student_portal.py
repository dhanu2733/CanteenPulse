"""Student portal view for the web app when signed in with role='student'."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from admin_dashboard.api_client import ApiClient
from admin_dashboard.components import ui


def render(client: ApiClient) -> None:
    include_demo = st.session_state.get("include_demo", True)
    ui.page_title(
        "CanteenPulse Student Portal",
        "Live queue estimate, crowd status, recommended visiting windows, menu availability and recent wait trends.",
    )

    current = client.current_queue(include_demo=include_demo)
    observation = current.get("observation")
    prediction = current.get("prediction") or {}
    crowd = (current.get("crowd_level") or "unknown").lower()
    crowd_colour = ui.CROWD_COLORS.get(crowd, ui.TOKENS["ink_soft"])
    age = current.get("age_minutes")
    is_stale = current.get("is_stale", True)

    ui.status_strip(
        ("Live Status", None),
        (
            f"Updated {age:.0f} min ago" if age is not None else "No observation yet",
            ui.TOKENS["packed"] if is_stale else ui.TOKENS["quiet"],
        ),
        (f"Crowd: {crowd.title()}", crowd_colour),
        (
            "Fallback formula" if prediction.get("is_fallback") else f"Model: {prediction.get('model_name', '—')}",
            ui.TOKENS["steady_ink"] if prediction.get("is_fallback") else ui.TOKENS["quiet"],
        ),
    )

    tab_home, tab_menu, tab_trends = st.tabs(["Queue & Best Times", "Food Menu", "Wait Trends"])

    with tab_home:
        wait_min = prediction.get("estimated_remaining_wait_minutes")
        wait_text = f"{wait_min:.1f} min" if wait_min is not None else "—"
        lower_s = prediction.get("confidence_lower_seconds")
        upper_s = prediction.get("confidence_upper_seconds")
        band = (
            f"80% range {lower_s / 60:.1f}–{upper_s / 60:.1f} min"
            if lower_s is not None and upper_s is not None
            else None
        )
        freshness = "Stale" if is_stale else "Fresh"
        age_note = f"{age:.0f} min ago · {observation.get('queue_length')} in queue" if (age is not None and observation) else "No recent observation"

        ui.tray(
            ui.cell(
                "Estimated remaining wait",
                wait_text,
                note=band or prediction.get("model_name", "baseline"),
                span=4,
                accent=crowd_colour,
                decision=True,
                extra_html=ui.wait_scale(wait_min, colour=crowd_colour),
            ),
            ui.cell(
                "Crowd status",
                crowd.title(),
                note=current.get("label_rule", ""),
                span=4,
                accent=crowd_colour,
            ),
            ui.cell(
                "Data freshness",
                freshness,
                note=age_note,
                span=4,
                accent=ui.TOKENS["steady_ink"] if is_stale else ui.TOKENS["quiet"],
            ),
        )
        if current.get("source_notice"):
            st.caption(current["source_notice"])

        st.subheader("Recommended visiting windows")
        best = client.best_times(limit=5, include_demo=include_demo)
        windows = best.get("windows", [])
        if windows:
            df = pd.DataFrame(windows)[
                ["day_label", "time_label", "expected_wait_minutes", "expected_queue_length", "crowd_level", "n_samples"]
            ].rename(
                columns={
                    "day_label": "Day",
                    "time_label": "Window",
                    "expected_wait_minutes": "Expected wait (min)",
                    "expected_queue_length": "Avg queue",
                    "crowd_level": "Crowd",
                    "n_samples": "Samples",
                }
            )
            df["Crowd"] = df["Crowd"].astype(str).str.title()
            st.dataframe(df, width="stretch", hide_index=True)
        else:
            ui.empty_state(best.get("note", "No visiting windows available yet."))

    with tab_menu:
        period = st.selectbox("Meal period", ["All", "breakfast", "lunch", "snack", "dinner"], key="student_meal_period")
        items = client.meals(meal_period=None if period == "All" else period, available_only=False)
        if items:
            df = pd.DataFrame(items)
            display_rows = []
            for row in items:
                price_val = row.get("price")
                display_rows.append(
                    {
                        "Item": row.get("name", "—"),
                        "Category": str(row.get("category", "")).title(),
                        "Meal period": str(row.get("meal_period", "")).title(),
                        "Price": f"₹{float(price_val):.0f}" if price_val is not None else "—",
                        "Availability": "Available" if row.get("is_available") else "Unavailable",
                        "Type": "Veg" if row.get("is_vegetarian") else "Non-veg",
                    }
                )
            st.dataframe(pd.DataFrame(display_rows), width="stretch", hide_index=True)
        else:
            ui.empty_state("No menu items published for this selection.")

    with tab_trends:
        days = st.slider("History window (days)", 3, 30, 7, key="student_trend_days")
        history = client.queue_history(days=days, include_demo=include_demo)
        stats = client.queue_stats(days=days, include_demo=include_demo)

        wt = stats.get("waiting_time_minutes", {})
        if wt.get("n"):
            ui.metric_row(
                [
                    ("Measured customers", wt["n"], None),
                    ("Average wait", f"{wt['mean']} min" if wt.get("mean") is not None else "—", None),
                    ("Median wait", f"{wt['median']} min" if wt.get("median") is not None else "—", None),
                    ("90th percentile", f"{wt['p90']} min" if wt.get("p90") is not None else "—", None),
                ]
            )

        hourly = history.get("hourly", [])
        if hourly:
            hdf = pd.DataFrame(hourly)
            fig = ui.base_figure("Average queue length by hour")
            fig.add_trace(
                go.Bar(
                    x=hdf["label"],
                    y=hdf["avg_queue_length"],
                    marker_color=ui.PALETTE["primary"],
                    name="Avg queue",
                )
            )
            fig.update_layout(yaxis_title="People in queue")
            st.plotly_chart(fig, width="stretch")
        else:
            ui.empty_state(history.get("note", "No hourly queue history in this window."))
