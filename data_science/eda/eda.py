"""Exploratory data analysis for CanteenPulse (DSA04 Units I–III).

Generates figures with Matplotlib (non-interactive ``Agg`` backend) and an
EDA report from the *actual* database contents.

Run::

    python -m data_science.eda.eda
    python -m data_science.eda.eda --real-only
"""

from __future__ import annotations

import argparse
from typing import Any

import matplotlib

matplotlib.use("Agg")  # headless rendering for scripts / CI

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from data_science.common import FIGURES_DIR, REPORTS_DIR, ensure_directories, population_label  # noqa: E402
from data_science.preprocessing.cleaning import (  # noqa: E402
    clean_queue_observations,
    clean_service_records,
    merge_sales_and_waste,
)
from data_science.common import load_frames  # noqa: E402

PLOT_STYLE = {
    "figure.figsize": (9, 4.5),
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.alpha": 0.25,
    "axes.titlesize": 12,
    "axes.labelsize": 10,
}
plt.rcParams.update(PLOT_STYLE)


def plot_queue_trends(queue: pd.DataFrame, path) -> str:
    if queue.empty:
        return "No queue observations available."
    daily = (
        queue.groupby(queue["observed_timestamp"].dt.date)
        .agg(avg_queue=("queue_length", "mean"), max_queue=("queue_length", "max"))
        .reset_index()
    )
    fig, ax = plt.subplots()
    ax.plot(daily["observed_timestamp"], daily["avg_queue"], marker="o", label="Mean queue length")
    ax.plot(daily["observed_timestamp"], daily["max_queue"], linestyle="--", alpha=0.7, label="Peak queue length")
    ax.set_title("Daily queue length (people waiting)")
    ax.set_xlabel("Date")
    ax.set_ylabel("People")
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return f"Daily queue trend over {len(daily)} day(s)."


def plot_hourly_demand(queue: pd.DataFrame, merged: pd.DataFrame, path) -> str:
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    if not queue.empty:
        hourly = queue.groupby("observed_hour")["queue_length"].mean()
        axes[0].bar(hourly.index, hourly.values, color="#3b82f6")
        axes[0].set_title("Mean queue length by hour of day")
        axes[0].set_xlabel("Hour (UTC)")
        axes[0].set_ylabel("People")
    else:
        axes[0].text(0.5, 0.5, "No queue observations", ha="center", va="center")
        axes[0].set_axis_off()

    if not merged.empty:
        by_period = merged.groupby("meal_period")["quantity_sold"].sum().sort_values(ascending=False)
        axes[1].bar(by_period.index, by_period.values, color="#10b981")
        axes[1].set_title("Portions sold by meal period")
        axes[1].set_xlabel("Meal period")
        axes[1].set_ylabel("Portions")
    else:
        axes[1].text(0.5, 0.5, "No sales records", ha="center", va="center")
        axes[1].set_axis_off()
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return "Hourly queue profile and meal-period sales volumes."


def plot_sales_distribution(merged: pd.DataFrame, path) -> str:
    if merged.empty:
        return "No sales records available."
    fig, ax = plt.subplots()
    for period, group in merged.groupby("meal_period"):
        ax.hist(group["quantity_sold"], bins=15, alpha=0.55, label=str(period))
    ax.set_title("Distribution of daily portions sold per item")
    ax.set_xlabel("Portions sold")
    ax.set_ylabel("Frequency")
    ax.legend(title="Meal period")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return "Portion-sales distribution by meal period."


def plot_queue_distribution(queue: pd.DataFrame, path) -> str:
    if queue.empty:
        return "No queue observations available."
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    axes[0].hist(queue["queue_length"], bins=20, color="#6366f1", alpha=0.8)
    axes[0].set_title("Queue-length distribution")
    axes[0].set_xlabel("People waiting")
    axes[0].set_ylabel("Observations")

    labelled = queue.dropna(subset=["remaining_wait_seconds"])
    if not labelled.empty:
        axes[1].scatter(
            labelled["queue_length"],
            labelled["remaining_wait_seconds"] / 60,
            alpha=0.5,
            color="#ef4444",
        )
        axes[1].set_title("Measured remaining wait vs queue length")
        axes[1].set_xlabel("Queue length at observation")
        axes[1].set_ylabel("Remaining wait (minutes)")
    else:
        axes[1].text(0.5, 0.5, "No measured remaining-wait labels", ha="center", va="center")
        axes[1].set_axis_off()
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return "Queue-length distribution and labelled wait relationship."


def plot_waste_summary(merged: pd.DataFrame, path) -> str:
    if merged.empty:
        return "No sales/preparation records available."
    daily = (
        merged.groupby("date")
        .agg(prepared=("quantity_prepared", "sum"), sold=("quantity_sold", "sum"),
             discarded=("quantity_discarded", "sum"), leftover=("quantity_leftover", "sum"))
        .reset_index()
    )
    fig, ax = plt.subplots()
    ax.bar(daily["date"], daily["prepared"], label="Prepared", alpha=0.45, color="#94a3b8")
    ax.bar(daily["date"], daily["sold"], label="Sold", alpha=0.8, color="#10b981")
    ax.bar(daily["date"], daily["discarded"], label="Discarded (waste)", color="#dc2626")
    ax.set_title("Prepared, sold and discarded portions per day")
    ax.set_xlabel("Date")
    ax.set_ylabel("Portions")
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return "Daily prepared/sold/discarded portions (leftover excluded from waste)."


def plot_correlation_heatmap(queue: pd.DataFrame, service: pd.DataFrame, path) -> pd.DataFrame:
    columns: dict[str, pd.Series] = {}
    if not queue.empty:
        columns["queue_length"] = pd.to_numeric(queue["queue_length"], errors="coerce")
        columns["active_counters"] = pd.to_numeric(queue["active_counters"], errors="coerce")
        columns["service_time_sec"] = pd.to_numeric(queue["recent_avg_service_time_sec"], errors="coerce")
        if "remaining_wait_seconds" in queue:
            columns["remaining_wait_min"] = pd.to_numeric(queue["remaining_wait_seconds"], errors="coerce") / 60
    if not service.empty:
        columns["historical_wait_min"] = pd.to_numeric(service["wait_minutes"], errors="coerce")

    frame = pd.DataFrame(columns).dropna(how="all")
    if frame.shape[1] < 2 or frame.dropna().shape[0] < 3:
        return frame.corr(numeric_only=True)

    corr = frame.corr(numeric_only=True)
    fig, ax = plt.subplots(figsize=(6.5, 5.5))
    image = ax.imshow(corr, cmap="coolwarm", vmin=-1, vmax=1)
    ax.set_xticks(range(len(corr.columns)))
    ax.set_xticklabels(corr.columns, rotation=45, ha="right", fontsize=9)
    ax.set_yticks(range(len(corr.columns)))
    ax.set_yticklabels(corr.columns, fontsize=9)
    for i in range(len(corr)):
        for j in range(len(corr)):
            value = corr.iloc[i, j]
            if pd.notna(value):
                ax.text(j, i, f"{value:.2f}", ha="center", va="center", fontsize=8, color="black")
    ax.set_title("Pearson correlation between queue features")
    fig.colorbar(image, ax=ax, shrink=0.8)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return corr


def run_eda(include_demo: bool = True) -> dict[str, Any]:
    ensure_directories()
    frames = load_frames(include_demo=include_demo)
    queue, queue_report = clean_queue_observations(frames["queue_observations"])
    service, service_report = clean_service_records(frames["service_records"])
    merged, merged_report = merge_sales_and_waste(frames)

    notes = {
        "queue_trends": plot_queue_trends(queue, FIGURES_DIR / "queue_trends.png"),
        "hourly_demand": plot_hourly_demand(queue, merged, FIGURES_DIR / "hourly_demand.png"),
        "sales_distribution": plot_sales_distribution(merged, FIGURES_DIR / "sales_distribution.png"),
        "queue_distribution": plot_queue_distribution(queue, FIGURES_DIR / "queue_distribution.png"),
        "waste": plot_waste_summary(merged, FIGURES_DIR / "waste_summary.png"),
    }
    corr = plot_correlation_heatmap(queue, service, FIGURES_DIR / "correlation_heatmap.png")
    notes["correlation"] = (
        "Correlation heatmap written to `correlation_heatmap.png`."
        if not corr.empty
        else "Not enough numeric data for a correlation heatmap."
    )

    finding_lines: list[str] = []
    if not queue.empty:
        busiest = queue.groupby("observed_hour")["queue_length"].mean().idxmax()
        quietest = queue.groupby("observed_hour")["queue_length"].mean().idxmin()
        finding_lines.append(
            f"- Busiest observed hour: **{int(busiest):02d}:00 UTC**; quietest: **{int(quietest):02d}:00 UTC**."
        )
        finding_lines.append(
            f"- Mean queue length: **{queue['queue_length'].mean():.1f}** people "
            f"(median {queue['queue_length'].median():.0f}, max {queue['queue_length'].max()})."
        )
    if not service.empty:
        finding_lines.append(
            f"- Mean historical waiting time: **{service['wait_minutes'].mean():.1f} min** "
            f"(median {service['wait_minutes'].median():.1f} min, n={len(service)})."
        )
    if not merged.empty:
        by_item = merged.groupby("name")["waste_pct"].mean().dropna().sort_values(ascending=False)
        if not by_item.empty:
            finding_lines.append(
                f"- Highest mean waste: **{by_item.index[0]}** at {by_item.iloc[0]:.1f}% of prepared portions discarded."
            )
        finding_lines.append(
            f"- Stock-out rows (item ran out): **{int(merged['stockout'].sum())}** — recorded sales understate "
            "demand on those days."
        )
    if not corr.empty and "queue_length" in corr and "remaining_wait_min" in corr:
        finding_lines.append(
            f"- Correlation between queue length and measured remaining wait: "
            f"**r = {corr.loc['queue_length', 'remaining_wait_min']:.2f}**."
        )

    lines = [
        "# Exploratory Data Analysis",
        "",
        f"Population: **{population_label(include_demo)}**",
        "",
        "Generated by `data_science/eda/eda.py` from the live database. Figures are in",
        "`data_science/evaluation/figures/`.",
        "",
        "## Key findings",
        "",
        *(finding_lines or ["- No operational data recorded yet."]),
        "",
        "## Figures",
        "",
        *[f"- `{name}`: {note}" for name, note in notes.items()],
        "",
        "## Data preparation applied",
        "",
        f"- Queue observations: {queue_report}",
        f"- Service records: {service_report}",
        f"- Sales/preparation/waste: {merged_report}",
        "",
        "## Limitations",
        "",
        "- Demo rows are synthetic; findings describe the simulator unless real data has been imported.",
        "- Timestamps are grouped by UTC hour; local time-of-day effects shift by the campus timezone.",
        "- Waiting time here is the historical total wait (arrival → service start), not a live estimate.",
        "",
    ]
    (REPORTS_DIR / "eda_report.md").write_text("\n".join(lines), encoding="utf-8")
    return {"notes": notes, "findings": finding_lines, "correlation": corr}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run CanteenPulse exploratory data analysis")
    parser.add_argument("--real-only", action="store_true")
    args = parser.parse_args()
    result = run_eda(include_demo=not args.real_only)
    for name, note in result["notes"].items():
        print(f"{name}: {note}")
    print("\nKey findings:")
    for line in result["findings"]:
        print(line)
    print(f"\nReport: {REPORTS_DIR / 'eda_report.md'}")


if __name__ == "__main__":
    main()
