"""Descriptive statistics, correlation and inferential statistics.

Implements DSA04 Unit III (descriptive statistics) and Unit IV (statistical
inference) on the operational data. Every number returned here is computed from
the rows the caller selected — nothing is pre-baked.
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

import numpy as np
from scipy import stats
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import MEAL_PERIODS
from app.core.utils import ensure_utc, iso, utcnow
from app.models import MealSale, QueueObservation, ServiceRecord


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _clean(values: Iterable[float | int | None]) -> np.ndarray:
    arr = np.array([float(v) for v in values if v is not None and not _is_nan(v)], dtype=float)
    return arr[np.isfinite(arr)]


def _is_nan(value: Any) -> bool:
    try:
        return bool(np.isnan(value))
    except (TypeError, ValueError):
        return False


def _r(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return None if not np.isfinite(out) else round(out, 4)


def describe(values: Sequence[float] | np.ndarray) -> dict[str, Any]:
    """Descriptive statistics for one numeric variable."""
    arr = _clean(values)
    n = int(arr.size)
    if n == 0:
        return {"n": 0, "note": "No valid observations for this variable."}

    q1, q3 = (float(np.percentile(arr, 25)), float(np.percentile(arr, 75)))
    iqr = q3 - q1
    lower_fence, upper_fence = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    outliers = arr[(arr < lower_fence) | (arr > upper_fence)]

    try:
        mode_values = stats.mode(arr, keepdims=False)
        mode = float(mode_values.mode)
        mode_count = int(mode_values.count)
    except (ValueError, TypeError):  # pragma: no cover - numpy/scipy edge cases
        mode, mode_count = None, 0

    result: dict[str, Any] = {
        "n": n,
        "mean": _r(arr.mean()),
        "median": _r(np.median(arr)),
        "mode": _r(mode),
        "mode_frequency": mode_count,
        "variance": _r(arr.var(ddof=1)) if n > 1 else None,
        "std_dev": _r(arr.std(ddof=1)) if n > 1 else None,
        "min": _r(arr.min()),
        "max": _r(arr.max()),
        "range": _r(arr.max() - arr.min()),
        "q1": _r(q1),
        "q3": _r(q3),
        "iqr": _r(iqr),
        "skewness": _r(stats.skew(arr)) if n > 2 else None,
        "kurtosis": _r(stats.kurtosis(arr)) if n > 3 else None,
        "outlier_count_iqr": int(outliers.size),
        "outlier_pct": _r(100 * outliers.size / n),
        "standard_error": _r(stats.sem(arr)) if n > 1 else None,
    }
    if n > 1:
        lo, hi = stats.t.interval(0.95, df=n - 1, loc=arr.mean(), scale=stats.sem(arr))
        result["mean_95_ci"] = [_r(lo), _r(hi)]
    return result


# --------------------------------------------------------------------------- #
# dataset extraction
# --------------------------------------------------------------------------- #
def wait_seconds(db: Session, include_demo: bool = True) -> tuple[np.ndarray, list[ServiceRecord]]:
    """Total historical waiting time = service_start_at - arrived_at."""
    stmt = select(ServiceRecord)
    if not include_demo:
        stmt = stmt.where(ServiceRecord.is_demo.is_(False))
    rows = list(db.scalars(stmt.order_by(ServiceRecord.arrived_at)))
    values = []
    for row in rows:
        arrived = ensure_utc(row.arrived_at)
        started = ensure_utc(row.service_start_at)
        if arrived and started:
            values.append((started - arrived).total_seconds())
    return _clean(values), rows


def queue_lengths(db: Session, include_demo: bool = True) -> np.ndarray:
    stmt = select(QueueObservation.queue_length)
    if not include_demo:
        stmt = stmt.where(QueueObservation.is_demo.is_(False))
    return _clean(db.scalars(stmt))


def sales_quantities(db: Session, include_demo: bool = True) -> np.ndarray:
    stmt = select(MealSale.quantity_sold)
    if not include_demo:
        stmt = stmt.where(MealSale.is_demo.is_(False))
    return _clean(db.scalars(stmt))


# --------------------------------------------------------------------------- #
# Module 5 - descriptive / correlation
# --------------------------------------------------------------------------- #
def descriptive_report(db: Session, include_demo: bool = True) -> dict[str, Any]:
    waits, _ = wait_seconds(db, include_demo)
    queues = queue_lengths(db, include_demo)
    sold = sales_quantities(db, include_demo)
    return {
        "generated_at": iso(utcnow()),
        "population": "demo+real" if include_demo else "real only",
        "variables": {
            "waiting_time_minutes": {
                "unit": "minutes",
                "source": "service_records (service_start_at - arrived_at)",
                "stats": _scale(describe(waits), 1 / 60),
            },
            "queue_length": {
                "unit": "people",
                "source": "queue_observations.queue_length",
                "stats": describe(queues),
            },
            "portions_sold": {
                "unit": "portions",
                "source": "meal_sales.quantity_sold",
                "stats": describe(sold),
            },
        },
    }


def _scale(stats_dict: dict[str, Any], factor: float) -> dict[str, Any]:
    scaled = dict(stats_dict)
    for key in (
        "mean",
        "median",
        "mode",
        "variance",
        "std_dev",
        "min",
        "max",
        "range",
        "q1",
        "q3",
        "iqr",
        "standard_error",
    ):
        if scaled.get(key) is not None:
            scaled[key] = round(float(scaled[key]) * factor, 4)
    if "mean_95_ci" in scaled:
        scaled["mean_95_ci"] = [round(v * factor, 4) for v in scaled["mean_95_ci"]]
    return scaled


def correlation_report(db: Session, include_demo: bool = True) -> dict[str, Any]:
    """Pearson correlation between queue length and measured remaining wait.

    The matrix is computed pairwise from queue observations that carry a
    measured forward wait, plus derived time features (hour of day).
    """
    stmt = select(QueueObservation).where(QueueObservation.remaining_wait_seconds.isnot(None))
    if not include_demo:
        stmt = stmt.where(QueueObservation.is_demo.is_(False))
    rows = list(db.scalars(stmt))

    if len(rows) < 3:
        return {
            "n": len(rows),
            "note": "At least 3 observations with a measured remaining wait are required.",
            "matrix": {},
        }

    variables: dict[str, list[float]] = {
        "queue_length": [],
        "remaining_wait_minutes": [],
        "active_counters": [],
        "recent_avg_service_time_sec": [],
        "hour_of_day": [],
    }
    for row in rows:
        observed = ensure_utc(row.observed_at)
        variables["queue_length"].append(float(row.queue_length))
        variables["remaining_wait_minutes"].append(float(row.remaining_wait_seconds or 0) / 60)
        variables["active_counters"].append(float(row.active_counters))
        variables["recent_avg_service_time_sec"].append(float(row.recent_avg_service_time_sec))
        variables["hour_of_day"].append(float(observed.hour + observed.minute / 60) if observed else 0.0)

    names = list(variables)
    matrix: dict[str, dict[str, float | None]] = {name: {} for name in names}
    pvalues: dict[str, dict[str, float | None]] = {name: {} for name in names}
    cov_arr = np.cov(np.array([variables[name] for name in names], dtype=float), ddof=1)
    covariance_matrix: dict[str, dict[str, float | None]] = {name: {} for name in names}
    for i, a in enumerate(names):
        for j, b in enumerate(names):
            covariance_matrix[a][b] = _r(cov_arr[i, j])
            if i == j:
                matrix[a][b] = 1.0
                pvalues[a][b] = 0.0
                continue
            x, y = np.array(variables[a]), np.array(variables[b])
            if x.std() == 0 or y.std() == 0:
                r, p = float("nan"), float("nan")
            else:
                r, p = stats.pearsonr(x, y)
            matrix[a][b] = _r(r)
            pvalues[a][b] = _r(p)

    factual = matrix["queue_length"]["remaining_wait_minutes"]
    return {
        "n": len(rows),
        "variables": names,
        "matrix": matrix,
        "p_values": pvalues,
        "covariance_matrix": covariance_matrix,
        "highlights": {
            "queue_length_vs_remaining_wait_r": factual,
            "interpretation": (
                "Strong positive association: longer queues are associated with longer measured waits."
                if factual is not None and factual >= 0.6
                else "Moderate/weak positive association between queue length and measured wait."
                if factual is not None and factual >= 0.2
                else "Little or no linear association in this sample."
            ),
            "caveat": "Correlation is not causation, and this sample mixes all meal periods.",
        },
    }


# --------------------------------------------------------------------------- #
# Module 5 - inferential statistics
# --------------------------------------------------------------------------- #
def inference_report(
    db: Session,
    include_demo: bool = True,
    metric: str = "waiting_time",
) -> dict[str, Any]:
    """Before/after comparison using an independent two-sample Welch t-test.

    Design note: ``service_records.operational_phase`` marks observations collected
    *before* an operational change and *after* it. Records are independent customers
    (not the same person twice), so an independent (Welch) test is used rather than a
    paired test. Mann-Whitney U is reported as a distribution-free robustness check.
    Without the ``after`` group the endpoint explains what is missing instead of
    inventing a result.
    """
    waits, rows = wait_seconds(db, include_demo)
    before: list[float] = []
    after: list[float] = []
    for row in rows:
        arrived, started = ensure_utc(row.arrived_at), ensure_utc(row.service_start_at)
        if not (arrived and started):
            continue
        seconds = (started - arrived).total_seconds()
        if row.operational_phase == "before":
            before.append(seconds)
        elif row.operational_phase == "after":
            after.append(seconds)

    before_arr, after_arr = _clean(before), _clean(after)
    base: dict[str, Any] = {
        "metric": "waiting_time_seconds",
        "metric_label": "Total waiting time (service_start - arrival)",
        "population": "demo+real" if include_demo else "real only",
        "design": {
            "groups": "independent customers grouped by operational_phase",
            "test": "Welch independent two-sample t-test (unequal variances), two-sided",
            "robustness_check": "Mann-Whitney U (distribution-free)",
        },
        "sample_size": {"before": int(before_arr.size), "after": int(after_arr.size)},
    }

    if before_arr.size < 2 or after_arr.size < 2:
        base.update(
            {
                "status": "insufficient_data",
                "message": (
                    "The hypothesis test needs at least 2 records flagged 'before' and 2 flagged "
                    "'after'. Record service timings with operational_phase set accordingly."
                ),
                "h0": "Mean waiting time before the intervention equals mean waiting time after it.",
                "h1": "Mean waiting time differs after the intervention.",
            }
        )
        return base

    t_stat, p_value = stats.ttest_ind(after_arr, before_arr, equal_var=False)
    diff = float(after_arr.mean() - before_arr.mean())
    se_diff = float(np.sqrt(after_arr.var(ddof=1) / after_arr.size + before_arr.var(ddof=1) / before_arr.size))
    df = (se_diff**4) / (
        (after_arr.var(ddof=1) / after_arr.size) ** 2 / (after_arr.size - 1)
        + (before_arr.var(ddof=1) / before_arr.size) ** 2 / (before_arr.size - 1)
    )
    crit = stats.t.ppf(0.975, df)
    ci_low, ci_high = diff - crit * se_diff, diff + crit * se_diff
    try:
        u_stat, u_p = stats.mannwhitneyu(after_arr, before_arr, alternative="two-sided")
    except ValueError:  # pragma: no cover - identical distributions
        u_stat, u_p = float("nan"), float("nan")

    alpha = 0.05
    significant = bool(p_value < alpha)
    before_desc, after_desc = describe(before_arr), describe(after_arr)
    base.update(
        {
            "status": "ok",
            "h0": "Mean waiting time before the intervention equals mean waiting time after it.",
            "h1": "Mean waiting time differs after the intervention.",
            "alpha": alpha,
            "groups": {
                "before": {
                    "n": int(before_arr.size),
                    "mean_seconds": before_desc["mean"],
                    "mean_minutes": _r(before_desc["mean"] / 60) if before_desc["mean"] else None,
                    "sd_seconds": before_desc["std_dev"],
                    "median_seconds": before_desc["median"],
                    "mean_95_ci_seconds": before_desc.get("mean_95_ci"),
                },
                "after": {
                    "n": int(after_arr.size),
                    "mean_seconds": after_desc["mean"],
                    "mean_minutes": _r(after_desc["mean"] / 60) if after_desc["mean"] else None,
                    "sd_seconds": after_desc["std_dev"],
                    "median_seconds": after_desc["median"],
                    "mean_95_ci_seconds": after_desc.get("mean_95_ci"),
                },
            },
            "point_estimate": {
                "mean_difference_seconds": _r(diff),
                "mean_difference_minutes": _r(diff / 60),
                "direction": "decrease" if diff < 0 else "increase",
                "pct_change": _r(100 * diff / before_arr.mean()) if before_arr.mean() else None,
            },
            "confidence_interval_95": {
                "low_seconds": _r(ci_low),
                "high_seconds": _r(ci_high),
                "low_minutes": _r(ci_low / 60),
                "high_minutes": _r(ci_high / 60),
                "df": _r(df),
            },
            "test": {
                "name": "Welch t-test",
                "statistic": _r(t_stat),
                "p_value": _r(p_value),
                "significant_at_0.05": significant,
            },
            "robustness": {
                "name": "Mann-Whitney U",
                "statistic": _r(u_stat),
                "p_value": _r(u_p),
                "agrees_with_t_test": bool((u_p < alpha) == significant) if np.isfinite(u_p) else None,
            },
            "interpretation": (
                f"Reject H0 at alpha={alpha}: the mean wait after the intervention differs from "
                f"before (difference {diff / 60:+.2f} min, 95% CI "
                f"[{ci_low / 60:+.2f}, {ci_high / 60:+.2f}] min, p={p_value:.4g})."
                if significant
                else f"Fail to reject H0 at alpha={alpha}: this sample does not show a statistically "
                f"significant change in mean waiting time (difference {diff / 60:+.2f} min, 95% CI "
                f"[{ci_low / 60:+.2f}, {ci_high / 60:+.2f}] min, p={p_value:.4g})."
            ),
            "limitations": [
                "Observational data: a significant difference is an association, not proof of causation.",
                "Groups are defined by when data was collected, not by random assignment.",
                "Waiting time ignores service duration and order size unless those are stratified.",
                "Small samples give wide intervals and low power; report n with every conclusion.",
            ],
        }
    )
    return base


def meal_period_breakdown(db: Session, include_demo: bool = True) -> list[dict[str, Any]]:
    """Mean waiting time and volume per meal period (grouping/aggregation demo)."""
    _, rows = wait_seconds(db, include_demo)
    buckets: dict[str, list[float]] = {period: [] for period in MEAL_PERIODS}
    for row in rows:
        arrived, started = ensure_utc(row.arrived_at), ensure_utc(row.service_start_at)
        if arrived and started and row.meal_period in buckets:
            buckets[row.meal_period].append((started - arrived).total_seconds())
    out = []
    for period, values in buckets.items():
        arr = _clean(values)
        out.append(
            {
                "meal_period": period,
                "n": int(arr.size),
                "mean_wait_minutes": _r(arr.mean() / 60) if arr.size else None,
                "median_wait_minutes": _r(float(np.median(arr)) / 60) if arr.size else None,
                "sd_wait_minutes": _r(arr.std(ddof=1) / 60) if arr.size > 1 else None,
            }
        )
    return out
