"""Demand forecasting: next-meal forecast, accuracy history and surplus signals."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from admin_dashboard.api_client import ApiClient, ApiError
from admin_dashboard.components import ui

MEAL_PERIODS = ["breakfast", "lunch", "snack", "dinner"]


def render(client: ApiClient) -> None:
    ui.page_title(
        "Demand forecasting",
        "Forecasts are per food item and meal period. Recommendations are advisory — nothing is changed "
        "automatically in the preparation plan.",
    )

    target = st.date_input("Forecast date", value=date.today() + timedelta(days=1), key="forecast_date")
    period = st.selectbox("Meal period", MEAL_PERIODS, index=1, key="forecast_period")
    include_demo = st.session_state.get("include_demo", True)

    forecast = None
    if st.button("Generate forecast", type="primary", key="generate_forecast"):
        try:
            forecast = client.predict_demand(target.isoformat(), period, include_demo=include_demo)
        except ApiError as exc:
            st.error(exc.message)
            if exc.details:
                st.json(exc.details)
        else:
            st.session_state["last_forecast"] = forecast

    forecast = forecast or st.session_state.get("last_forecast")
    if forecast:
        st.caption(
            f"{forecast['meal_period'].title()} · {forecast['date']} · model `{forecast['model_version']}`"
            + (" · baseline fallback" if forecast["is_fallback"] else "")
        )
        ui.metric_row(
            [
                ("Predicted portions", forecast["total_predicted_portions"], None),
                ("Items", len(forecast["items"]), None),
                ("Trained models", sum(1 for item in forecast["items"] if not item["is_fallback"]), None),
                ("Baseline fallback", sum(1 for item in forecast["items"] if item["is_fallback"]), None),
            ]
        )
        frame = pd.DataFrame(forecast["items"])
        st.dataframe(
            frame.rename(
                columns={
                    "food_item_name": "Item",
                    "predicted_portions": "Predicted",
                    "baseline_portions": "Historical mean",
                    "recommended_prepare": "Suggest prepare",
                    "method": "Method",
                    "is_fallback": "Fallback",
                    "stockout_days_last_14": "Stock-outs (14d)",
                    "confidence_lower": "Lower",
                    "confidence_upper": "Upper",
                }
            )[
                ["Item", "Predicted", "Historical mean", "Suggest prepare", "Lower", "Upper", "Method", "Fallback", "Stock-outs (14d)"]
            ],
            width="stretch",
            hide_index=True,
        )
        st.info(forecast["note"], icon="ℹ️")

        figure = ui.base_figure("Predicted versus historical-mean portions")
        figure.add_trace(go.Bar(x=frame["food_item_name"], y=frame["predicted_portions"], name="Predicted", marker_color=ui.PALETTE["primary"]))
        figure.add_trace(go.Bar(x=frame["food_item_name"], y=frame["baseline_portions"], name="Historical mean", marker_color=ui.PALETTE["slate"]))
        figure.update_layout(barmode="group", yaxis_title="Portions")
        st.plotly_chart(figure, width="stretch")
    else:
        ui.empty_state("Generate a forecast to see predicted portions per item.")

    st.markdown("---")
    st.subheader("Forecast versus actual")
    days = st.slider("History window (days)", 3, 60, 14, key="demand_days")
    history = client.demand_history(days=days, include_demo=include_demo)

    if history["daily"]:
        daily = pd.DataFrame(history["daily"])
        figure = ui.base_figure("Prepared, sold and discarded portions")
        figure.add_trace(go.Scatter(x=daily["date"], y=daily["quantity_prepared"], name="Prepared", line=dict(color=ui.PALETTE["slate"])))
        figure.add_trace(go.Scatter(x=daily["date"], y=daily["quantity_sold"], name="Sold", line=dict(color=ui.PALETTE["green"], width=3)))
        figure.add_trace(go.Bar(x=daily["date"], y=daily["quantity_discarded"], name="Discarded", marker_color=ui.PALETTE["red"]))
        st.plotly_chart(figure, width="stretch")

        daily["surplus_pct"] = daily.apply(
            lambda row: round(100 * row["quantity_leftover"] / row["quantity_prepared"], 2)
            if row["quantity_prepared"]
            else None,
            axis=1,
        )
        st.caption(
            "Potential surplus is leftover food as a share of preparation. It becomes waste only when "
            "actually discarded."
        )
        ui.dataframe(daily)
    else:
        ui.empty_state("No sales records in this window.")

    if history["rows"]:
        st.subheader("Item-level detail")
        rows = pd.DataFrame(history["rows"])
        rows["surplus_pct"] = rows.apply(
            lambda row: round(100 * row["quantity_leftover"] / row["quantity_prepared"], 2)
            if row["quantity_prepared"]
            else None,
            axis=1,
        )
        st.dataframe(
            rows.rename(
                columns={
                    "date": "Date",
                    "meal_period": "Period",
                    "food_item_name": "Item",
                    "quantity_sold": "Sold",
                    "quantity_prepared": "Prepared",
                    "quantity_leftover": "Leftover",
                    "quantity_discarded": "Discarded",
                    "stockout": "Sold out",
                    "surplus_pct": "Surplus %",
                }
            )[
                ["Date", "Period", "Item", "Prepared", "Sold", "Leftover", "Discarded", "Surplus %", "Sold out"]
            ],
            width="stretch",
            hide_index=True,
        )
        st.caption(history["definition"])

    stockouts = [row for row in history["rows"] if row.get("stockout")]
    if stockouts:
        st.warning(
            f"{len(stockouts)} item/day combinations sold out in this window — recorded sales understate "
            "demand on those days.",
            icon="📉",
        )
        rows_df = pd.DataFrame(history["rows"])
        summary = (
            rows_df.groupby("food_item_name", as_index=False)
            .agg(
                stockout_events=("stockout", "sum"),
                total_records=("stockout", "count"),
            )
        )
        summary = summary[summary["stockout_events"] > 0].sort_values(
            ["stockout_events", "food_item_name"], ascending=[False, True]
        )
        if not summary.empty:
            summary["stockout_rate_pct"] = (100.0 * summary["stockout_events"] / summary["total_records"]).round(1)
            st.subheader("Frequently unavailable / stocked-out items")
            st.dataframe(
                summary.rename(
                    columns={
                        "food_item_name": "Item",
                        "stockout_events": "Stock-out events",
                        "total_records": "Observed meal slots",
                        "stockout_rate_pct": "Stock-out rate (%)",
                    }
                ),
                width="stretch",
                hide_index=True,
            )

    with st.expander("Recent stored forecasts"):
        ui.dataframe(history["forecasts"])
