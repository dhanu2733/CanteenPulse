"""Machine-learning analytics: model status, evaluation metrics and training."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from admin_dashboard.api_client import ApiClient, ApiError
from admin_dashboard.components import ui


def _metric_rows(models: dict, unit_key: str, unit_label: str) -> pd.DataFrame:
    rows = []
    for name, metrics in models.items():
        rows.append(
            {
                "Model": name,
                "Test samples": metrics.get("n"),
                f"MAE ({unit_label})": metrics.get(unit_key),
                f"RMSE ({unit_label})": metrics.get(unit_key.replace("mae", "rmse")),
                "R²": metrics.get("r2"),
            }
        )
    return pd.DataFrame(rows)


def render(client: ApiClient) -> None:
    ui.page_title(
        "Machine learning analytics",
        "Metrics come from a chronological hold-out split. A model is promoted only when it beats the "
        "historical-mean baseline; otherwise the documented fallback stays active.",
    )

    status = client.ml_status()
    wait = status["wait_model"]
    demand = status["demand_model"]

    ui.metric_row(
        [
            ("Wait model", wait["model_name"], f"v{wait['model_version']}"),
            ("Serving mode", "Fallback" if wait["is_fallback"] else "Trained model", wait.get("note")),
            ("Labelled observations", f"{wait['labelled_observations_available']} / {wait['min_training_samples']}",
             "Minimum required for a chronological split"),
            ("Demand artefact", "Available" if demand["available"] else "Baseline", f"v{demand['model_version']}"),
        ]
    )

    st.subheader("Train models")
    st.caption("Training runs synchronously against the stored data. Existing artefacts stay in place if data is insufficient.")
    columns = st.columns(3)
    for column, (label, model) in zip(
        columns, [("Train wait model", "wait"), ("Train demand models", "demand"), ("Train everything", "all")]
    ):
        with column:
            if st.button(label, width="stretch", key=f"train_{model}"):
                try:
                    with st.spinner("Training…"):
                        result = client.train(model)
                except ApiError as exc:
                    st.error(exc.message)
                else:
                    st.session_state["training_result"] = result
                    st.cache_data.clear()

    if "training_result" in st.session_state:
        result = st.session_state["training_result"]
        with st.expander("Latest training output", expanded=True):
            if "wait" in result:
                st.markdown(
                    f"**Wait model:** {result['wait']['status']} · "
                    f"{result['wait'].get('message', '')} · serving `{result['wait'].get('model_version')}`"
                )
            if "demand" in result:
                st.markdown(
                    f"**Demand models:** {result['demand']['status']} · "
                    f"{result['demand']['n_series_trained']} series trained · `{result['demand']['model_version']}`"
                )

    st.markdown("---")
    st.subheader("Scheduled retraining")
    st.caption(
        "The API retrains the wait model on an interval and records every attempt — including runs that kept "
        "the baseline or found too little data. The manual run below uses the same code path."
    )
    try:
        history = client.training_runs(limit=25)
    except ApiError as exc:
        st.error(exc.message)
    else:
        schedule = history["schedule"]
        if schedule["enabled"]:
            st.success(
                f"Scheduler active · every {schedule['interval_hours']} h · next run {ui.timestamp(schedule['next_run_at'])}",
                icon="⏱️",
            )
        else:
            st.info(
                "The scheduler is not running in this API process (RETRAIN_ENABLED=false). Manual runs still work.",
                icon="ℹ️",
            )

        if st.button("Run retraining now", key="retrain_now", width="stretch"):
            try:
                with st.spinner("Retraining the wait model…"):
                    result = client.retrain()
            except ApiError as exc:
                st.error(exc.message)
            else:
                st.session_state["retrain_result"] = result
                st.cache_data.clear()
                st.rerun()

        if "retrain_result" in st.session_state:
            run = st.session_state["retrain_result"]
            st.markdown(
                f"**Last manual run:** {run['status']} · samples {run.get('n_samples')} · "
                f"serving `{run.get('model_version')}` · {run.get('message') or run.get('error') or ''}"
            )

        if history["items"]:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Started": row["started_at"],
                            "Trigger": row["trigger"],
                            "Status": row["status"],
                            "Samples": row["n_samples"],
                            "Train/Test": (
                                f"{row['n_train']}/{row['n_test']}"
                                if row["n_train"] is not None
                                else "—"
                            ),
                            "Selected model": row["selected_model"] or "—",
                            "Version": row["model_version"],
                            "Test MAE (s)": (
                                (
                                    row["metrics"].get("models", {}).get(row["selected_model"], {})
                                    or {}
                                ).get("mae_seconds")
                                if row["selected_model"]
                                else None
                            ),
                            "Seconds": row["duration_seconds"],
                        }
                        for row in history["items"]
                    ]
                ),
                width="stretch",
                hide_index=True,
            )
            unflagged = [
                row
                for row in history["items"]
                if row["status"] in {"failed", "insufficient_data"}
            ]
            if unflagged:
                with st.expander(
                    f"Messages from {len(unflagged)} run(s) that did not promote a model"
                ):
                    for row in unflagged:
                        st.markdown(
                            f"**#{row['id']} · {row['status']}** — "
                            f"{row.get('error') or row.get('message')}"
                        )
        else:
            ui.empty_state(
                "No retraining runs recorded yet. The scheduler writes a row on its next run, "
                "or press “Run retraining now” above."
            )

    st.markdown("---")
    evaluation = client.ml_evaluation(include_demo=st.session_state.get("include_demo", True))
    wait_metrics = evaluation["wait_model"]["metrics"]

    st.subheader("Queue wait model comparison")
    if wait_metrics:
        table = _metric_rows(wait_metrics, "mae_seconds", "seconds")
        st.dataframe(table, width="stretch", hide_index=True)
        figure = ui.base_figure("Test-set MAE by model (lower is better)")
        figure.add_trace(
            go.Bar(
                x=table["Model"],
                y=table["MAE (seconds)"],
                marker_color=[ui.PALETTE["slate"] if name == "historical_mean_baseline" else ui.PALETTE["primary"] for name in table["Model"]],
            )
        )
        figure.update_layout(yaxis_title="MAE (seconds)")
        st.plotly_chart(figure, width="stretch")
    else:
        ui.empty_state(evaluation["wait_model"]["status"].get("note", "Train a model to see metrics."))

    crowd = evaluation["crowd_classification"]
    st.subheader("Crowd classification")
    if crowd.get("status") == "ok":
        st.caption(crowd["label_provenance"])
        rows = pd.DataFrame(
            [
                {
                    "Classifier": name,
                    "Accuracy": metrics["accuracy"],
                    "Precision (macro)": metrics["precision_macro"],
                    "Recall (macro)": metrics["recall_macro"],
                    "F1 (macro)": metrics["f1_macro"],
                }
                for name, metrics in crowd["models"].items()
            ]
        )
        st.dataframe(rows, width="stretch", hide_index=True)
        with st.expander("Confusion matrices and decision-tree rules"):
            for name, metrics in crowd["models"].items():
                st.markdown(f"**{name}** · labels {metrics['confusion_matrix']['labels']}")
                st.dataframe(
                    pd.DataFrame(
                        metrics["confusion_matrix"]["rows_actual_columns_predicted"],
                        columns=metrics["confusion_matrix"]["labels"],
                        index=metrics["confusion_matrix"]["labels"],
                    )
                )
            st.code("\n".join(crowd["decision_tree_rules"]) or "No rules available.", language="text")
        st.warning(crowd["circularity_note"], icon="⚠️")
    else:
        ui.empty_state(crowd.get("message", "Not enough labelled observations for crowd classification."))

    patterns = evaluation["operating_patterns"]
    st.subheader("Operating patterns (K-means)")
    if patterns.get("status") == "ok":
        st.caption(
            f"{patterns['algorithm']} · k={patterns['n_clusters']} · silhouette={patterns['silhouette_score']}"
        )
        st.dataframe(pd.DataFrame(patterns["clusters"]), width="stretch", hide_index=True)
    else:
        ui.empty_state(patterns.get("message", "Not enough profiles for clustering."))

    st.markdown("---")
    st.subheader("Prediction history")
    predictions = client.predictions(limit=50)
    if predictions["items"]:
        formatted_rows = []
        for row in predictions["items"]:
            out = row.get("output")
            if isinstance(out, dict):
                if "estimated_remaining_wait_minutes" in out:
                    summary_out = f"{out.get('estimated_remaining_wait_minutes')} min ({out.get('crowd_level', '—')})"
                elif "total_predicted_portions" in out:
                    summary_out = f"{out.get('total_predicted_portions')} portions ({out.get('meal_period', '')})"
                else:
                    summary_out = ", ".join(f"{k}={v}" for k, v in list(out.items())[:3])
            else:
                summary_out = str(out)
            formatted_rows.append(
                {
                    "Time": ui.timestamp(row["created_at"]),
                    "Type": row["prediction_type"],
                    "Model": row["model_name"],
                    "Version": row["model_version"],
                    "Fallback": "Yes" if row["is_fallback"] else "No",
                    "Summary": summary_out,
                }
            )
        st.dataframe(pd.DataFrame(formatted_rows), width="stretch", hide_index=True)
    else:
        ui.empty_state("No predictions have been stored yet.")

    with st.expander("Artefact registry and rules"):
        ui.dataframe(status["artifacts"])
        st.json({"rules": status["rules"], "demand_model": demand})
        st.json(evaluation["limitations"])
