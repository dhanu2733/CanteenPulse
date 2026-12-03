"""Meal management: menu items, preparation, sales and leftovers."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from admin_dashboard.api_client import ApiClient, ApiError
from admin_dashboard.components import ui

MEAL_PERIODS = ["breakfast", "lunch", "snack", "dinner"]
CATEGORIES = ["breakfast", "main", "snack", "beverage", "dessert"]


def _item_options(meals: list[dict]) -> dict[str, int]:
    return {f"{item['name']} (#{item['food_item_id']})": item["food_item_id"] for item in meals}


def render(client: ApiClient) -> None:
    ui.page_title(
        "Meal management",
        "Record what was prepared, sold and left over. Sales cannot exceed preparation, and leftovers are "
        "kept separate from discarded food.",
    )

    meals = client.meals()
    options = _item_options(meals)

    today_tab, menu_tab, records_tab = st.tabs(["Today's menu", "Add / edit items", "Record meal data"])

    with today_tab:
        menu = client.meals(available_only=False)
        if menu:
            frame = pd.DataFrame(menu)[
                ["name", "category", "meal_period", "price", "is_available", "is_vegetarian", "quantity_prepared", "quantity_sold"]
            ].rename(
                columns={
                    "name": "Item",
                    "category": "Category",
                    "meal_period": "Period",
                    "price": "Price (₹)",
                    "is_available": "Available",
                    "is_vegetarian": "Veg",
                    "quantity_prepared": "Prepared",
                    "quantity_sold": "Sold",
                }
            )
            st.dataframe(frame, width="stretch", hide_index=True)
            st.caption("`Prepared`/`Sold` are today's totals for the item; blank means not recorded yet.")
        else:
            ui.empty_state("No food items yet. Add one in the next tab.")

        st.subheader("Today's sales and waste")
        include_demo = st.session_state.get("include_demo", True)
        today = date.today().isoformat()
        history = client.sales_history(days=1, include_demo=include_demo)
        ui.dataframe(
            [
                {
                    "item": row["food_item_name"],
                    "meal_period": row["meal_period"],
                    "sold": row["quantity_sold"],
                    "revenue": row["revenue"],
                }
                for row in history["rows"]
                if str(row["date"]) == today
            ]
        )

    with menu_tab:
        left, right = st.columns(2, gap="large")
        with left:
            st.subheader("Add a food item")
            with st.form("add_item_form"):
                name = st.text_input("Item name", placeholder="e.g. Veg Biryani")
                category = st.selectbox("Category", CATEGORIES, index=1)
                price = st.number_input("Price (₹)", min_value=0.0, max_value=10000.0, value=70.0, step=5.0)
                vegetarian = st.checkbox("Vegetarian", value=True)
                periods = st.multiselect("Publish on today's menu for", MEAL_PERIODS, default=["lunch"])
                submitted = st.form_submit_button("Add item", type="primary", width="stretch")
            if submitted:
                try:
                    created = client.create_meal(
                        {
                            "canteen_id": 1,
                            "name": name,
                            "category": category,
                            "price": float(price),
                            "is_vegetarian": vegetarian,
                            "meal_periods": periods,
                        }
                    )
                except ApiError as exc:
                    st.error(exc.message)
                else:
                    st.success(f"Added {created['name']} (#{created['id']}).")
                    st.cache_data.clear()

        with right:
            st.subheader("Update availability / price")
            if not options:
                ui.empty_state("Add an item first.")
            else:
                with st.form("update_item_form"):
                    label = st.selectbox("Item", list(options))
                    available = st.checkbox("Available for students", value=True)
                    override_price = st.number_input(
                        "Menu price override (₹, 0 = keep item price)", min_value=0.0, max_value=10000.0, value=0.0
                    )
                    period = st.selectbox("Meal period", MEAL_PERIODS, index=1, key="update_period")
                    date_value = st.date_input("Date", key="update_date")
                    submitted = st.form_submit_button("Save menu changes", width="stretch")
                if submitted:
                    payload = {
                        "date": date_value.isoformat(),
                        "meal_period": period,
                        "is_available": available,
                    }
                    if override_price > 0:
                        payload["price_override"] = float(override_price)
                    try:
                        client.update_meal(options[label], payload)
                    except ApiError as exc:
                        st.error(exc.message)
                    else:
                        st.success("Menu updated.")
                        st.cache_data.clear()

    with records_tab:
        if not options:
            ui.empty_state("Add a food item before recording operations.")
            return

        col1, col2, col3 = st.columns(3, gap="large")
        with col1:
            st.subheader("Preparation")
            with st.form("preparation_form"):
                label = st.selectbox("Item", list(options), key="prep_item")
                date_value = st.date_input("Date", key="prep_date")
                period = st.selectbox("Meal period", MEAL_PERIODS, index=1, key="prep_period")
                quantity = st.number_input("Portions prepared", min_value=0, max_value=5000, value=80, step=5)
                submitted = st.form_submit_button("Save preparation", width="stretch")
            if submitted:
                try:
                    client.record_preparation(
                        {
                            "canteen_id": 1,
                            "food_item_id": options[label],
                            "date": date_value.isoformat(),
                            "meal_period": period,
                            "quantity_prepared": int(quantity),
                        }
                    )
                except ApiError as exc:
                    st.error(exc.message)
                else:
                    st.success("Preparation recorded.")
                    st.cache_data.clear()

        with col2:
            st.subheader("Sales")
            with st.form("sales_form"):
                label = st.selectbox("Item", list(options), key="sale_item")
                date_value = st.date_input("Date", key="sale_date")
                period = st.selectbox("Meal period", MEAL_PERIODS, index=1, key="sale_period")
                quantity = st.number_input("Portions sold", min_value=0, max_value=5000, value=60, step=1)
                submitted = st.form_submit_button("Save sales", width="stretch")
            if submitted:
                try:
                    sale = client.record_sale(
                        {
                            "canteen_id": 1,
                            "food_item_id": options[label],
                            "date": date_value.isoformat(),
                            "meal_period": period,
                            "quantity_sold": int(quantity),
                        }
                    )
                except ApiError as exc:
                    st.error(exc.message)
                    if exc.details:
                        st.json(exc.details)
                else:
                    st.success(f"Sales recorded · revenue ₹{sale.get('revenue') or 0:,.2f}.")
                    st.cache_data.clear()

        with col3:
            st.subheader("Leftovers and waste")
            st.caption("Leftover is remaining food. Only *discarded* food counts as waste.")
            with st.form("waste_form"):
                label = st.selectbox("Item", list(options), key="waste_item")
                date_value = st.date_input("Date", key="waste_date")
                period = st.selectbox("Meal period", MEAL_PERIODS, index=1, key="waste_period")
                leftover = st.number_input("Portions left over", min_value=0, max_value=5000, value=12, step=1)
                discarded = st.number_input("Portions discarded", min_value=0, max_value=5000, value=4, step=1)
                donated = st.number_input("Portions donated", min_value=0, max_value=5000, value=2, step=1)
                submitted = st.form_submit_button("Save waste record", width="stretch")
            if submitted:
                try:
                    record = client.record_waste(
                        {
                            "canteen_id": 1,
                            "food_item_id": options[label],
                            "date": date_value.isoformat(),
                            "meal_period": period,
                            "quantity_leftover": int(leftover),
                            "quantity_discarded": int(discarded),
                            "quantity_donated": int(donated),
                        }
                    )
                except ApiError as exc:
                    st.error(exc.message)
                    if exc.details:
                        st.json(exc.details)
                else:
                    st.success(
                        f"Waste recorded · {record['waste_pct_of_prepared'] or 0:.2f}% of prepared portions discarded."
                    )
                    st.cache_data.clear()
