"""Food-waste analytics: daily/weekly waste, item breakdown and recommendations."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from admin_dashboard.api_client import ApiClient
from admin_dashboard.components import ui


def render(client: ApiClient) -> None:
    include_demo = st.session_state.get("include_demo", True)

    ui.page_title(
        "Food waste analytics",
        "Waste = discarded food. Leftovers are remaining food and are reported separately; potential "
        "surplus is derived, never stored as waste.",
    )

    days = st.slider("Window (days)", 7, 120, 30, key="waste_days")
    data = client.waste_analytics(days=days, include_demo=include_demo)
    totals = data["totals"]

    if not totals["quantity_prepared"]:
        ui.empty_state("No preparation records in this window. Record meal operations first.")
        st.caption("Waste percentage = discarded ÷ prepared × 100.")
        return

    ui.metric_row(
        [
            ("Prepared", f"{totals['quantity_prepared']:,}", None),
            ("Sold", f"{totals['quantity_sold']:,}", f"Sell-through {totals['sell_through_pct']}%"),
            ("Leftover", f"{totals['quantity_leftover']:,}", "Remaining food, not waste"),
            ("Discarded (waste)", f"{totals['quantity_discarded']:,}", "Actually thrown away"),
            ("Donated", f"{totals['quantity_donated']:,}", None),
            ("Waste %", f"{totals['waste_pct_of_prepared']}%", "Discarded ÷ prepared"),
        ]
    )

    previous = data["previous_window"]
    if previous["quantity_prepared"]:
        delta = data["change_vs_previous"]["waste_pct_points"]
        direction = "lower" if (delta or 0) < 0 else "higher"
        st.caption(
            f"Previous equal-length window: {previous['waste_pct_of_prepared']}% waste. "
            f"Change: {abs(delta or 0):.2f} percentage points {direction}."
        )

    daily = pd.DataFrame(data["daily"])
    if not daily.empty:
        figure = ui.base_figure("Daily prepared, sold and discarded portions")
        figure.add_trace(go.Bar(x=daily["bucket"], y=daily["quantity_prepared"], name="Prepared", marker_color=ui.PALETTE["slate"], opacity=0.45))
        figure.add_trace(go.Bar(x=daily["bucket"], y=daily["quantity_sold"], name="Sold", marker_color=ui.PALETTE["green"]))
        figure.add_trace(go.Bar(x=daily["bucket"], y=daily["quantity_discarded"], name="Discarded", marker_color=ui.PALETTE["red"]))
        figure.update_layout(barmode="overlay", yaxis_title="Portions", height=340)
        st.plotly_chart(figure, width="stretch")

        figure2 = ui.base_figure("Daily waste percentage of prepared food")
        figure2.add_trace(
            go.Scatter(
                x=daily["bucket"],
                y=daily["waste_pct_of_prepared"],
                mode="lines+markers",
                line=dict(color=ui.PALETTE["red"], width=2),
                name="Waste %",
            )
        )
        figure2.update_layout(yaxis_title="Waste %", height=280)
        st.plotly_chart(figure2, width="stretch")

    left, right = st.columns([1.1, 0.9], gap="large")
    with left:
        st.subheader("Item-level waste")
        items = pd.DataFrame(data["items"])
        if items.empty:
            ui.empty_state("No per-item waste records yet.")
        else:
            figure = ui.base_figure("Discarded portions by item")
            ordered = items.sort_values("quantity_discarded", ascending=True)
            figure.add_trace(go.Bar(x=ordered["quantity_discarded"], y=ordered["food_item_name"], orientation="h", marker_color=ui.PALETTE["amber"]))
            figure.update_layout(height=max(280, 26 * len(ordered)))
            st.plotly_chart(figure, width="stretch")
            st.dataframe(
                items.rename(
                    columns={
                        "food_item_name": "Item",
                        "quantity_prepared": "Prepared",
                        "quantity_sold": "Sold",
                        "quantity_leftover": "Leftover",
                        "quantity_discarded": "Discarded",
                        "quantity_donated": "Donated",
                        "waste_pct_of_prepared": "Waste %",
                        "surplus_pct_of_prepared": "Surplus %",
                        "stockout_days": "Sold out (days)",
                    }
                )[
                    ["Item", "Prepared", "Sold", "Leftover", "Discarded", "Donated", "Waste %", "Surplus %", "Sold out (days)"]
                ],
                width="stretch",
                hide_index=True,
            )

    with right:
        st.subheader("Weekly trend")
        weekly = pd.DataFrame(data["weekly"])
        if not weekly.empty:
            figure = ui.base_figure("Weekly discarded portions")
            figure.add_trace(go.Bar(x=weekly["bucket"], y=weekly["quantity_discarded"], marker_color=ui.PALETTE["red"]))
            figure.update_layout(yaxis_title="Portions discarded", height=280)
            st.plotly_chart(figure, width="stretch")
        else:
            ui.empty_state("Not enough data for a weekly view.")

        st.subheader("Recommendations")
        if data["recommendations"]:
            for recommendation in data["recommendations"]:
                st.markdown(f"- {recommendation['message']}")
            st.caption("Advisory only: preparation quantities are never changed automatically.")
        else:
            st.success("No waste or stock-out signal above the reporting thresholds.")

    with st.expander("Definitions and data provenance"):
        st.json(data["definitions"])
        st.write(
            f"Population: {'demo + real rows' if include_demo else 'real rows only'} · "
            f"window start {data['window_start']} · generated {ui.timestamp(data['generated_at'])}."
        )
