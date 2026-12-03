"""Statistical reports: descriptive statistics, correlation and hypothesis test."""

from __future__ import annotations

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from admin_dashboard.api_client import ApiClient
from admin_dashboard.components import ui

DATASETS = {
    "Waiting time (service records)": "waits",
    "Queue length (observations)": "queue",
    "Portions sold (sales)": "sales",
}


def render(client: ApiClient) -> None:
    include_demo = st.session_state.get("include_demo", True)
    ui.page_title(
        "Statistical reports",
        "Descriptive statistics, correlation and a before/after hypothesis test computed from the stored records.",
    )

    label = st.selectbox("Dataset", list(DATASETS), key="stats_dataset")
    descriptive = client.descriptive(DATASETS[label], include_demo=include_demo)
    stats = descriptive["stats"]

    if stats.get("n"):
        ui.metric_row(
            [
                ("Samples", stats["n"], None),
                ("Mean", stats.get("mean"), f"Unit: {descriptive['unit']}"),
                ("Median", stats.get("median"), None),
                ("Std. deviation", stats.get("std_dev"), "Sample (n−1) denominator"),
                ("Mode", stats.get("mode"), f"frequency {stats.get('mode_frequency')}"),
                ("95% CI of mean", None if not stats.get("mean_95_ci") else f"{stats['mean_95_ci'][0]} – {stats['mean_95_ci'][1]}", None),
            ]
        )
        detail = pd.DataFrame(
            [
                {"statistic": key, "value": value}
                for key, value in stats.items()
                if key not in {"note", "mean_95_ci"}
            ]
        )
        with st.expander("All descriptive statistics"):
            st.dataframe(detail, width="stretch", hide_index=True)
        st.caption(f"Population: {descriptive.get('population')} · source: {descriptive.get('source')}")
    else:
        ui.empty_state(stats.get("note", "No data for this dataset yet."))

    st.markdown("---")
    st.subheader("Correlation analysis")
    correlation = client.correlation(include_demo=include_demo)
    if correlation.get("matrix"):
        names = correlation["variables"]
        matrix = pd.DataFrame(
            [[correlation["matrix"][row][column] for column in names] for row in names],
            columns=names,
            index=names,
        )
        figure = go.Figure(
            data=go.Heatmap(
                z=matrix.values,
                x=names,
                y=names,
                zmin=-1,
                zmax=1,
                colorscale="RdBu",
                text=matrix.round(2).values,
                texttemplate="%{text}",
            )
        )
        figure.update_layout(height=420, template="plotly_white", title="Pearson correlation")
        st.plotly_chart(figure, width="stretch")
        st.info(correlation["highlights"]["interpretation"])
        st.caption(correlation["highlights"]["caveat"])
        with st.expander("p-values"):
            st.dataframe(
                pd.DataFrame(
                    [[correlation["p_values"][row][column] for column in names] for row in names],
                    columns=names,
                    index=names,
                ).round(4)
            )
        if correlation.get("covariance_matrix"):
            with st.expander("Covariance matrix (sample, ddof=1)"):
                st.dataframe(
                    pd.DataFrame(
                        [[correlation["covariance_matrix"][row][column] for column in names] for row in names],
                        columns=names,
                        index=names,
                    ).round(4)
                )
    else:
        ui.empty_state(correlation.get("note", "At least 3 observations with measured remaining waits are needed."))

    st.markdown("---")
    st.subheader("Hypothesis test: before vs after")
    inference = client.inference(include_demo=include_demo)
    st.markdown(f"**H₀:** {inference['h0']}")
    st.markdown(f"**H₁:** {inference['h1']}")

    if inference.get("status") == "ok":
        groups = inference["groups"]
        ui.metric_row(
            [
                ("n (before / after)", f"{inference['sample_size']['before']} / {inference['sample_size']['after']}", None),
                ("Mean before", f"{groups['before']['mean_minutes']} min", None),
                ("Mean after", f"{groups['after']['mean_minutes']} min", None),
                ("Mean difference", f"{inference['point_estimate']['mean_difference_minutes']} min",
                 inference["point_estimate"]["direction"]),
                ("p-value", f"{inference['test']['p_value']:.4g}", "Welch two-sample t-test"),
                ("Significant at α=0.05", "Yes" if inference["test"]["significant_at_0.05"] else "No", None),
            ]
        )
        st.markdown(
            f"**95% CI for the difference:** "
            f"[{inference['confidence_interval_95']['low_minutes']}, "
            f"{inference['confidence_interval_95']['high_minutes']}] minutes · "
            f"t = {inference['test']['statistic']} · df = {inference['confidence_interval_95']['df']}"
        )
        st.success(inference["interpretation"])
        st.caption(
            f"Robustness check: {inference['robustness']['name']} p = {inference['robustness']['p_value']} "
            f"(agrees: {inference['robustness']['agrees_with_t_test']})"
        )
        figure = ui.base_figure("Mean waiting time per group (95% CI)")
        figure.add_trace(
            go.Bar(
                x=["Before", "After"],
                y=[groups["before"]["mean_minutes"], groups["after"]["mean_minutes"]],
                marker_color=[ui.PALETTE["slate"], ui.PALETTE["green"]],
                error_y=dict(
                    type="data",
                    array=[
                        (groups["before"]["mean_95_ci_seconds"][1] - groups["before"]["mean_95_ci_seconds"][0]) / 120
                        if groups["before"].get("mean_95_ci_seconds")
                        else 0,
                        (groups["after"]["mean_95_ci_seconds"][1] - groups["after"]["mean_95_ci_seconds"][0]) / 120
                        if groups["after"].get("mean_95_ci_seconds")
                        else 0,
                    ],
                ),
            )
        )
        figure.update_layout(yaxis_title="Minutes", height=300)
        st.plotly_chart(figure, width="stretch")
        with st.expander("Statistical limitations"):
            for item in inference["limitations"]:
                st.markdown(f"- {item}")
    else:
        ui.empty_state(inference.get("message", "Not enough data for the test."))
        st.caption("Tag service records with `operational_phase` = before/after to enable this test.")

    st.markdown("---")
    report = {
        "descriptive": descriptive,
        "correlation": correlation,
        "inference": inference,
    }
    st.download_button(
        "Download statistical report (JSON)",
        data=json.dumps(report, indent=2, default=str),
        file_name="canteenpulse_statistical_report.json",
        mime="application/json",
        width="stretch",
        key="download_statistics",
    )

    with st.expander("Data quality summary"):
        quality = client.data_quality(include_demo=include_demo)
        st.write(f"Status: **{quality['status']}**")
        rows = [
            {"dataset": name, "rows": values.get("rows", 0), **{k: v for k, v in values.items() if k != "rows" and not isinstance(v, dict)}}
            for name, values in quality["datasets"].items()
        ]
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        for issue in quality["issues"]:
            st.markdown(f"- {issue}")
