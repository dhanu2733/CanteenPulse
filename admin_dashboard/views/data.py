"""Data management: CSV import/export, templates, validation and demo cleanup."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from admin_dashboard.api_client import ApiClient, ApiError
from admin_dashboard.components import ui

KINDS = {
    "Queue observations": "queue_observations",
    "Service records": "service_records",
    "Food preparation": "food_preparation",
    "Meal sales": "meal_sales",
    "Food waste": "food_waste",
}


def render(client: ApiClient) -> None:
    include_demo = st.session_state.get("include_demo", True)
    ui.page_title(
        "Data management",
        "Import validated CSV files, export datasets or download collection templates. Imports are validated "
        "row by row and rejected rows are reported with their line numbers.",
    )

    import_tab, export_tab, quality_tab = st.tabs(["Import CSV", "Export & templates", "Validation report"])

    with import_tab:
        left, right = st.columns([1, 1], gap="large")
        with left:
            label = st.selectbox("Dataset", list(KINDS), key="import_kind")
            kind = KINDS[label]
            uploaded = st.file_uploader("CSV file (UTF-8)", type=["csv"], key="import_file")
            dry_run = st.checkbox("Validate only (dry run)", value=True, key="import_dry_run")
            is_demo = st.checkbox("Flag imported rows as DEMO DATA", value=False, key="import_is_demo")
            submitted = st.button(
                "Import file", type="primary", width="stretch", key="import_submit"
            )
            if submitted:
                if uploaded is None:
                    st.warning("Choose a CSV file first.")
                else:
                    try:
                        result = client.import_csv(
                            kind, uploaded.name, uploaded.getvalue(), dry_run=dry_run, is_demo=is_demo
                        )
                    except ApiError as exc:
                        st.error(exc.message)
                        if exc.details:
                            st.json(exc.details)
                    else:
                        st.success(result["message"])
                        st.cache_data.clear()
                        st.dataframe(
                            pd.DataFrame(
                                [
                                    {"inserted": result["inserted"], "updated": result["updated"], "rejected": result["skipped"]}
                                ]
                            ),
                            width="stretch",
                            hide_index=True,
                        )
                        if result["errors"]:
                            st.warning("Rows that were rejected:")
                            st.dataframe(pd.DataFrame(result["errors"]), width="stretch", hide_index=True)

        with right:
            st.subheader("How the import works")
            st.markdown(
                "- Required columns are checked before any row is processed.\n"
                "- Each row is validated with the same rules as the API forms.\n"
                "- Invalid rows are skipped and reported; valid rows are imported.\n"
                "- Existing rows with the same key are updated, not duplicated.\n"
                "- Use *Validate only* first to see what would change.\n"
                "- Demo rows are flagged `is_demo=true` and can be deleted in one click."
            )
            st.info(
                "Tip: download the matching template below, fill it at the counter, then import it here.",
                icon="📄",
            )

    with export_tab:
        left, right = st.columns(2, gap="large")
        with left:
            st.subheader("Download dataset")
            label = st.selectbox("Dataset", list(KINDS), key="export_kind")
            include = st.checkbox("Include DEMO DATA rows", value=include_demo, key="export_include_demo")
            if st.button("Prepare download", key="export_prepare", width="stretch"):
                try:
                    content = client.export_csv(KINDS[label], include_demo=include)
                except ApiError as exc:
                    st.error(exc.message)
                else:
                    st.download_button(
                        "Save CSV",
                        data=content,
                        file_name=f"{KINDS[label]}.csv",
                        mime="text/csv",
                        width="stretch",
                        key="export_download",
                    )
                    st.caption(f"{len(content)} bytes prepared.")

        with right:
            st.subheader("Collection templates")
            templates_cache = st.session_state.setdefault("_templates_cache", {})
            for label, kind in KINDS.items():
                if kind not in templates_cache:
                    try:
                        templates_cache[kind] = client.template_csv(kind)
                    except ApiError as exc:
                        st.error(exc.message)
                        break
                st.download_button(
                    f"{label} template",
                    data=templates_cache[kind],
                    file_name=f"{kind}_template.csv",
                    mime="text/csv",
                    width="stretch",
                    key=f"template_{kind}",
                )

        st.markdown("---")
        st.subheader("Danger zone")
        st.caption("Deletes only rows flagged is_demo=true. Real records are never touched.")
        confirm = st.checkbox("I understand this deletes demo rows", key="confirm_delete_demo")
        if st.button("Delete DEMO DATA", disabled=not confirm, key="delete_demo"):
            try:
                result = client.delete_demo()
            except ApiError as exc:
                st.error(exc.message)
            else:
                st.success(f"Deleted demo rows: {result['deleted']}")
                st.cache_data.clear()

    with quality_tab:
        quality = client.data_quality(include_demo=include_demo)
        st.write(f"Status: **{quality['status']}** · population: {quality['population']}")
        rows = []
        for name, values in quality["datasets"].items():
            flat = {key: value for key, value in values.items() if not isinstance(value, dict)}
            rows.append({"dataset": name, **flat})
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

        if quality["issues"]:
            st.subheader("Issues found")
            for issue in quality["issues"]:
                st.markdown(f"- {issue}")
        else:
            st.success("No validation issues found.")

        with st.expander("Checks that were run"):
            for check in quality["checks_run"]:
                st.markdown(f"- {check}")
