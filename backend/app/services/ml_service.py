"""Machine learning service: wait-time regression, crowd classification, patterns.

Non-negotiable rules implemented here (see ``SYSTEM_ARCHITECTURE.md`` §5):

* the target for the wait model is ``queue_observations.remaining_wait_seconds`` —
  a *forward* wait measured at that snapshot, never another customer's
  ``service_start - arrival``;
* the train/test split is chronological (the test set is strictly later in time);
* scalers live inside an sklearn ``Pipeline`` and are therefore fitted on the
  training fold only;
* a historical-mean baseline is always evaluated, and a trained model is only
  promoted to the serving artefact when it beats that baseline on the test set;
* every metric is returned together with its sample counts. Nothing is invented.

Artefacts are stored as ``<MODEL_DIR>/wait_model.joblib`` plus a human-readable
``wait_model_meta.json``.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.cluster import KMeans
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    mean_absolute_error,
    mean_squared_error,
    precision_recall_fscore_support,
    r2_score,
    silhouette_score,
)
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor, export_text
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import (
    CROWD_LABEL_RULE,
    MEAL_PERIODS,
    ORDER_COMPLEXITY_FACTORS,
    crowd_level_for_wait,
)
from app.core.utils import clamp, dumps, ensure_utc, iso, utcnow
from app.models import PredictionHistory, QueueObservation

WAIT_FEATURES = [
    "queue_length",
    "active_counters",
    "available_staff",
    "recent_avg_service_time_sec",
    "order_complexity_factor",
    "meal_period_index",
    "day_of_week",
    "hour_of_day",
]

LABEL_ORDER = ["low", "moderate", "high"]
FALLBACK_MODEL_NAME = "queueing_formula"
FALLBACK_MODEL_VERSION = "baseline-formula-v1"
_CACHE: dict[str, tuple[float, dict]] = {}


# --------------------------------------------------------------------------- #
# feature engineering
# --------------------------------------------------------------------------- #
def feature_vector(
    queue_length: int,
    active_counters: int,
    available_staff: int,
    recent_avg_service_time_sec: float,
    order_complexity: str,
    meal_period: str,
    moment: datetime,
) -> list[float]:
    """Features that are all known *at prediction time* (no leakage)."""
    local = ensure_utc(moment) or utcnow()
    return [
        float(queue_length),
        float(active_counters),
        float(max(available_staff, 0)),
        float(recent_avg_service_time_sec),
        float(ORDER_COMPLEXITY_FACTORS.get(order_complexity, 1.15)),
        float(MEAL_PERIODS.index(meal_period)) if meal_period in MEAL_PERIODS else 1.0,
        float(local.weekday()),
        float(local.hour + local.minute / 60.0),
    ]


def _observation_features(row: QueueObservation) -> list[float]:
    return feature_vector(
        queue_length=row.queue_length,
        active_counters=row.active_counters,
        available_staff=row.available_staff,
        recent_avg_service_time_sec=row.recent_avg_service_time_sec,
        order_complexity=row.order_complexity,
        meal_period=row.meal_period,
        moment=ensure_utc(row.observed_at) or utcnow(),
    )


# --------------------------------------------------------------------------- #
# artefact handling
# --------------------------------------------------------------------------- #
def _artifact_dir() -> Path:
    path = Path(settings.MODEL_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _artifact_path(name: str) -> Path:
    return _artifact_dir() / f"{name}_model.joblib"


def _meta_path(name: str) -> Path:
    return _artifact_dir() / f"{name}_meta.json"


def save_artifact(name: str, payload: dict) -> dict:
    path = _artifact_path(name)
    joblib.dump(payload, path)
    meta = {key: value for key, value in payload.items() if key != "pipeline"}
    _meta_path(name).write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")
    _CACHE.pop(name, None)
    return meta


def load_artifact(name: str) -> dict | None:
    path = _artifact_path(name)
    if not path.exists():
        return None
    mtime = path.stat().st_mtime
    cached = _CACHE.get(name)
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        payload = joblib.load(path)
    except Exception:  # pragma: no cover - corrupted artefact
        return None
    if not isinstance(payload, dict):
        return None
    _CACHE[name] = (mtime, payload)
    return payload


def artifact_registry() -> list[dict]:
    directory = _artifact_dir()
    entries = []
    for path in sorted(directory.glob("*.joblib")):
        stat = path.stat()
        meta_file = directory / path.name.replace("_model.joblib", "_meta.json")
        version = None
        if meta_file.exists():
            try:
                version = json.loads(meta_file.read_text(encoding="utf-8")).get("version")
            except (ValueError, OSError):
                version = None
        entries.append(
            {
                "artifact": path.name,
                "size_bytes": stat.st_size,
                "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat().replace("+00:00", "Z"),
                "model_version": version,
            }
        )
    return entries


# --------------------------------------------------------------------------- #
# metrics
# --------------------------------------------------------------------------- #
def _regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    n = int(y_true.size)
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    r2 = float(r2_score(y_true, y_pred)) if n > 1 else None
    return {
        "n": n,
        "mae_seconds": round(mae, 2),
        "rmse_seconds": round(rmse, 2),
        "mae_minutes": round(mae / 60, 2),
        "rmse_minutes": round(rmse / 60, 2),
        "r2": None if r2 is None else round(r2, 4),
    }


# --------------------------------------------------------------------------- #
# baseline: deterministic queueing estimate
# --------------------------------------------------------------------------- #
def fallback_seconds(
    queue_length: int,
    active_counters: int,
    available_staff: int,
    recent_avg_service_time_sec: float,
    order_complexity: str = "mixed",
) -> float:
    """Explainable queueing estimate used when no trained model is available.

    ``wait = L * s * complexity / effective_counters`` where
    ``s`` is the recent average service time. Staff beyond the open counters help,
    but with diminishing returns (each spare hand adds a quarter of a counter).
    """
    counters = max(int(active_counters), 1)
    spare = max(int(available_staff) - counters, 0)
    effective = counters + 0.25 * spare
    factor = ORDER_COMPLEXITY_FACTORS.get(order_complexity, 1.15)
    service = float(recent_avg_service_time_sec) if recent_avg_service_time_sec else 45.0
    return max(float(queue_length) * service * factor / effective, 0.0)


def _fallback_prediction(
    queue_length: int,
    active_counters: int,
    available_staff: int,
    recent_avg_service_time_sec: float,
    order_complexity: str,
    n_labelled: int,
) -> dict[str, Any]:
    seconds = fallback_seconds(
        queue_length, active_counters, available_staff, recent_avg_service_time_sec, order_complexity
    )
    seconds = clamp(seconds, 0.0, 7200.0)
    return {
        "estimated_remaining_wait_seconds": int(round(seconds)),
        "estimated_remaining_wait_minutes": round(seconds / 60, 1),
        "confidence_lower_seconds": int(max(seconds * 0.7, 0)),
        "confidence_upper_seconds": int(min(seconds * 1.4, 7200)),
        "crowd_level": crowd_level_for_wait(seconds),
        "label_rule": CROWD_LABEL_RULE,
        "model_name": FALLBACK_MODEL_NAME,
        "model_version": FALLBACK_MODEL_VERSION,
        "is_fallback": True,
        "n_training_samples": n_labelled,
        "prediction_timestamp": iso(utcnow()),
        "explanation": (
            "Fallback queueing estimate: queue_length × recent_avg_service_time × complexity "
            "÷ effective counters. Train a model once enough labelled observations exist."
        ),
    }


# --------------------------------------------------------------------------- #
# prediction
# --------------------------------------------------------------------------- #
def count_labelled_observations(db: Session) -> int:
    stmt = select(QueueObservation.id).where(QueueObservation.remaining_wait_seconds.isnot(None))
    return len(list(db.scalars(stmt)))


def predict_wait(
    db: Session,
    *,
    queue_length: int,
    active_counters: int,
    available_staff: int,
    recent_avg_service_time_sec: float,
    order_complexity: str = "mixed",
    meal_period: str = "lunch",
    at_time: datetime | None = None,
    canteen_id: int | None = None,
    persist: bool = False,
    user_id: int | None = None,
) -> dict[str, Any]:
    """Predict the *remaining* wait for a new arrival under the given conditions."""
    moment = ensure_utc(at_time) or utcnow()
    vector = feature_vector(
        queue_length,
        active_counters,
        available_staff,
        recent_avg_service_time_sec,
        order_complexity,
        meal_period,
        moment,
    )
    artifact = load_artifact("wait")
    if artifact is None:
        result = _fallback_prediction(
            queue_length,
            active_counters,
            available_staff,
            recent_avg_service_time_sec,
            order_complexity,
            count_labelled_observations(db),
        )
    else:
        pipeline: Pipeline = artifact["pipeline"]
        raw = float(pipeline.predict(np.array([vector], dtype=float))[0])
        seconds = clamp(raw, 15.0, 7200.0)
        residual_sd = float(artifact.get("residual_sd") or max(seconds * 0.25, 30.0))
        low = clamp(seconds - 1.2816 * residual_sd, 0.0, seconds)
        high = clamp(seconds + 1.2816 * residual_sd, seconds, 7200.0)
        result = {
            "estimated_remaining_wait_seconds": int(round(seconds)),
            "estimated_remaining_wait_minutes": round(seconds / 60, 1),
            "confidence_lower_seconds": int(round(low)),
            "confidence_upper_seconds": int(round(high)),
            "crowd_level": crowd_level_for_wait(seconds),
            "label_rule": CROWD_LABEL_RULE,
            "model_name": artifact.get("model_name", "unknown"),
            "model_version": artifact.get("version", "unknown"),
            "is_fallback": False,
            "n_training_samples": int(artifact.get("n_train", 0)) + int(artifact.get("n_test", 0)),
            "prediction_timestamp": iso(utcnow()),
            "explanation": "Prediction from the trained model artefact; interval is ~80% (1.2816 × residual SD).",
        }

    result["inputs_echo"] = {
        "queue_length": queue_length,
        "active_counters": active_counters,
        "available_staff": available_staff,
        "recent_avg_service_time_sec": recent_avg_service_time_sec,
        "order_complexity": order_complexity,
        "meal_period": meal_period,
        "at_time": iso(moment),
        "features": dict(zip(WAIT_FEATURES, vector)),
    }

    if persist:
        db.add(
            PredictionHistory(
                canteen_id=canteen_id,
                prediction_type="queue_wait",
                model_name=result["model_name"],
                model_version=result["model_version"],
                input_payload=dumps(result["inputs_echo"]),
                output_payload=dumps(
                    {
                        "estimated_remaining_wait_seconds": result["estimated_remaining_wait_seconds"],
                        "crowd_level": result["crowd_level"],
                        "confidence_lower_seconds": result["confidence_lower_seconds"],
                        "confidence_upper_seconds": result["confidence_upper_seconds"],
                    }
                ),
                is_fallback=result["is_fallback"],
                user_id=user_id,
            )
        )
        db.commit()
    return result


# --------------------------------------------------------------------------- #
# training - queue wait regression
# --------------------------------------------------------------------------- #
def _labelled_observations(db: Session, include_demo: bool) -> list[QueueObservation]:
    stmt = select(QueueObservation).where(QueueObservation.remaining_wait_seconds.isnot(None))
    if not include_demo:
        stmt = stmt.where(QueueObservation.is_demo.is_(False))
    rows = [row for row in db.scalars(stmt) if ensure_utc(row.observed_at) is not None]
    rows.sort(key=lambda row: ensure_utc(row.observed_at))
    return rows


def train_wait_model(db: Session, include_demo: bool = True) -> dict[str, Any]:
    rows = _labelled_observations(db, include_demo)
    n = len(rows)
    required = settings.MIN_TRAINING_SAMPLES
    base: dict[str, Any] = {
        "model": "wait",
        "target": "queue_observations.remaining_wait_seconds",
        "label_definition": "Forward wait measured for that queue snapshot (seconds).",
        "n_samples": n,
        "required_samples": required,
        "include_demo": include_demo,
        "features": WAIT_FEATURES,
    }

    if n < required:
        base.update(
            {
                "status": "insufficient_data",
                "message": (
                    f"{n} labelled observations available; at least {required} are required for a "
                    "chronological train/test split. The documented queueing fallback stays active."
                ),
                "models": {},
                "selected_model": None,
                "is_fallback": True,
                "model_version": FALLBACK_MODEL_VERSION,
            }
        )
        return base

    X = np.array([_observation_features(row) for row in rows], dtype=float)
    y = np.array([float(row.remaining_wait_seconds or 0) for row in rows], dtype=float)

    split = int(n * 0.8)
    split = min(max(split, 5), n - 1)
    train_X, test_X = X[:split], X[split:]
    train_y, test_y = y[:split], y[split:]

    baseline_pred = np.full(test_y.shape, float(train_y.mean()))
    results: dict[str, dict[str, Any]] = {"historical_mean_baseline": _regression_metrics(test_y, baseline_pred)}

    fitted: dict[str, Pipeline] = {}
    candidates = {
        "linear_regression": LinearRegression(),
        "decision_tree_cart": DecisionTreeRegressor(max_depth=6, min_samples_leaf=3, random_state=42),
    }
    for name, estimator in candidates.items():
        pipeline = Pipeline([("scaler", StandardScaler()), ("model", estimator)])
        pipeline.fit(train_X, train_y)
        pred = pipeline.predict(test_X)
        metrics = _regression_metrics(test_y, np.asarray(pred, dtype=float))
        metrics["residual_sd_seconds"] = round(float(np.std(test_y - pred, ddof=1)), 2) if test_y.size > 1 else None
        results[name] = metrics
        fitted[name] = pipeline

    best_name = min(fitted, key=lambda key: results[key]["mae_seconds"])
    baseline_mae = results["historical_mean_baseline"]["mae_seconds"]
    promoted = results[best_name]["mae_seconds"] < baseline_mae

    base.update(
        {
            "n_train": int(train_y.size),
            "n_test": int(test_y.size),
            "split": "chronological 80/20 (test set is strictly later in time)",
            "models": results,
            "selected_model": best_name if promoted else None,
            "baseline_model": "historical_mean_baseline",
            "beat_baseline": promoted,
            "is_fallback": not promoted,
            "limitations": [
                "Labels are measured forward waits; manual measurement cadence limits sample size.",
                "Meal period and weekday enter as ordinal codes, which linear models approximate.",
                f"Only {n} labelled observations; intervals are wide and the test set is small.",
            ],
        }
    )

    if not promoted:
        base.update(
            {
                "status": "baseline_kept",
                "message": (
                    "No candidate beat the historical-mean baseline on the held-out test set, so the "
                    "baseline fallback remains the serving method."
                ),
                "model_version": FALLBACK_MODEL_VERSION,
            }
        )
        return base

    version = utcnow().strftime("%Y%m%dT%H%M%SZ")
    payload = {
        "name": "wait",
        "version": version,
        "model_name": best_name,
        "target": "remaining_wait_seconds",
        "features": WAIT_FEATURES,
        "pipeline": fitted[best_name],
        "n_train": int(train_y.size),
        "n_test": int(test_y.size),
        "residual_sd": results[best_name].get("residual_sd_seconds") or 60.0,
        "metrics": results,
        "trained_at": iso(utcnow()),
        "include_demo": include_demo,
    }
    save_artifact("wait", payload)
    base.update(
        {
            "status": "trained",
            "model_version": version,
            "is_fallback": False,
            "message": f"{best_name} beat the historical-mean baseline on MAE and is now serving predictions.",
            "trained_at": payload["trained_at"],
        }
    )
    return base


def wait_model_status(db: Session) -> dict[str, Any]:
    artifact = load_artifact("wait")
    labelled = count_labelled_observations(db)
    if artifact is None:
        return {
            "available": False,
            "model_name": FALLBACK_MODEL_NAME,
            "model_version": FALLBACK_MODEL_VERSION,
            "is_fallback": True,
            "trained_at": None,
            "n_training_samples": labelled,
            "labelled_observations_available": labelled,
            "min_training_samples": settings.MIN_TRAINING_SAMPLES,
            "target": "remaining_wait_seconds",
            "metrics": {},
            "fallback_method": "queue_length × recent_avg_service_time × complexity ÷ effective counters",
            "note": "No trained artefact yet; predictions use the documented queueing fallback.",
        }
    return {
        "available": True,
        "model_name": artifact.get("model_name"),
        "model_version": artifact.get("version"),
        "is_fallback": False,
        "trained_at": artifact.get("trained_at"),
        "n_training_samples": int(artifact.get("n_train", 0)) + int(artifact.get("n_test", 0)),
        "labelled_observations_available": labelled,
        "min_training_samples": settings.MIN_TRAINING_SAMPLES,
        "target": artifact.get("target"),
        "metrics": artifact.get("metrics", {}),
        "fallback_method": "not used while a trained artefact is available",
        "note": "Predictions come from the saved artefact; fallback is used only if it cannot be loaded.",
    }


# --------------------------------------------------------------------------- #
# crowd classification (kNN / CART / logistic regression)
# --------------------------------------------------------------------------- #
def crowd_classification(db: Session, include_demo: bool = True) -> dict[str, Any]:
    """Classify crowd level from queue conditions.

    The labels are *derived* from each observation's measured remaining wait with
    the documented threshold rule. This is deliberate: there is no human crowd
    annotation in the dataset, and inventing one would be dishonest. Because the
    labels are a deterministic function of the measured wait, these metrics show
    how well a classifier reproduces the documented rule — they are not evidence
    of skill against an independent real-world crowd label.
    """
    rows = _labelled_observations(db, include_demo)
    n = len(rows)
    base: dict[str, Any] = {
        "task": "crowd_level classification",
        "n_samples": n,
        "label_rule": CROWD_LABEL_RULE,
        "label_provenance": (
            "Derived from queue_observations.remaining_wait_seconds using the documented threshold "
            "rule; no hand-authored crowd labels exist."
        ),
        "features": WAIT_FEATURES,
    }
    if n < settings.MIN_TRAINING_SAMPLES:
        base.update(
            {
                "status": "insufficient_data",
                "message": f"{n} labelled observations available; at least {settings.MIN_TRAINING_SAMPLES} are required.",
                "models": {},
            }
        )
        return base

    X = np.array([_observation_features(row) for row in rows], dtype=float)
    y = np.array([crowd_level_for_wait(float(row.remaining_wait_seconds or 0)) for row in rows])
    if len(set(y.tolist())) < 2:
        base.update(
            {
                "status": "insufficient_data",
                "message": "All labelled observations fall in one crowd class; at least two are needed.",
                "class_counts": {label: int((y == label).sum()) for label in LABEL_ORDER},
                "models": {},
            }
        )
        return base

    split = min(max(int(n * 0.8), 5), n - 1)
    train_X, test_X, train_y, test_y = X[:split], X[split:], y[:split], y[split:]
    neighbours = max(1, min(5, train_X.shape[0]))

    classifiers = {
        "knn": KNeighborsClassifier(n_neighbors=neighbours),
        "decision_tree_classifier": DecisionTreeClassifier(max_depth=4, random_state=42),
        "logistic_regression": LogisticRegression(max_iter=2000),
    }
    models: dict[str, Any] = {}
    tree_rules: list[str] = []
    for name, estimator in classifiers.items():
        pipeline = Pipeline([("scaler", StandardScaler()), ("model", estimator)])
        pipeline.fit(train_X, train_y)
        pred = pipeline.predict(test_X)
        precision, recall, f1, _ = precision_recall_fscore_support(
            test_y, pred, average="macro", zero_division=0
        )
        models[name] = {
            "accuracy": round(float(accuracy_score(test_y, pred)), 4),
            "precision_macro": round(float(precision), 4),
            "recall_macro": round(float(recall), 4),
            "f1_macro": round(float(f1), 4),
            "confusion_matrix": {
                "labels": LABEL_ORDER,
                "rows_actual_columns_predicted": confusion_matrix(test_y, pred, labels=LABEL_ORDER).tolist(),
            },
            "n_train": int(train_y.size),
            "n_test": int(test_y.size),
        }
        if name == "decision_tree_classifier":
            tree_rules = export_text(
                pipeline.named_steps["model"], feature_names=WAIT_FEATURES, decimals=2
            ).splitlines()

    base.update(
        {
            "status": "ok",
            "split": "chronological 80/20",
            "class_counts": {label: int((y == label).sum()) for label in LABEL_ORDER},
            "models": models,
            "decision_tree_rules": tree_rules,
            "circularity_note": (
                "Labels come from the measured-wait thresholds, so a high score means the model "
                "reproduces that rule from queue conditions — not that it predicts a pareto-optimal "
                "human judgement of crowding."
            ),
        }
    )
    return base


# --------------------------------------------------------------------------- #
# K-means operating patterns
# --------------------------------------------------------------------------- #
def operating_patterns(db: Session, include_demo: bool = True, n_clusters: int = 3) -> dict[str, Any]:
    """Cluster recurring operating profiles (weekday × hour) with K-means."""
    from collections import defaultdict

    stmt = select(QueueObservation)
    if not include_demo:
        stmt = stmt.where(QueueObservation.is_demo.is_(False))
    rows = list(db.scalars(stmt))
    if not rows:
        return {"status": "insufficient_data", "message": "No queue observations available.", "clusters": []}

    buckets: dict[tuple[int, int], list[float]] = defaultdict(list)
    waits: dict[tuple[int, int], list[float]] = defaultdict(list)
    for row in rows:
        observed = ensure_utc(row.observed_at)
        if observed is None:
            continue
        key = (observed.weekday(), observed.hour)
        buckets[key].append(float(row.queue_length))
        if row.remaining_wait_seconds is not None:
            waits[key].append(float(row.remaining_wait_seconds) / 60.0)
        else:
            waits[key].append(
                fallback_seconds(
                    row.queue_length,
                    row.active_counters,
                    row.available_staff,
                    row.recent_avg_service_time_sec,
                    row.order_complexity,
                )
                / 60.0
            )

    keys = sorted(buckets)
    if len(keys) < max(6, n_clusters * 2):
        return {
            "status": "insufficient_data",
            "message": f"{len(keys)} distinct weekday-hour profiles; need at least {max(6, n_clusters * 2)}.",
            "clusters": [],
        }

    X = np.array(
        [
            [
                float(np.mean(buckets[key])),
                float(np.mean(waits[key])),
                float(key[1]),
                float(key[0]),
            ]
            for key in keys
        ],
        dtype=float,
    )
    features = ["mean_queue_length", "mean_wait_minutes", "hour_of_day", "day_of_week"]

    k = int(min(max(n_clusters, 2), len(keys) - 1))
    scaled = StandardScaler().fit_transform(X)
    model = KMeans(n_clusters=k, n_init=10, random_state=42)
    labels = model.fit_predict(scaled)
    silhouette = float(silhouette_score(scaled, labels)) if 2 <= k < len(keys) else None

    order = np.argsort([X[labels == cluster][:, 1].mean() for cluster in range(k)])
    names = ["quiet", "normal", "peak"] if k == 3 else ["quiet", "peak"] if k == 2 else [f"cluster_{i}" for i in range(k)]
    cluster_payload = []
    for rank, cluster in enumerate(order):
        mask = labels == cluster
        members = [key for key, flag in zip(keys, mask) if flag]
        cluster_payload.append(
            {
                "cluster_id": int(cluster),
                "label": names[rank] if rank < len(names) else f"cluster_{rank}",
                "n_profiles": int(mask.sum()),
                "mean_queue_length": round(float(X[mask][:, 0].mean()), 2),
                "mean_wait_minutes": round(float(X[mask][:, 1].mean()), 2),
                "hours": sorted({int(key[1]) for key in members}),
                "weekdays": sorted({int(key[0]) for key in members}),
                "sample_profiles": [
                    {"weekday": int(key[0]), "hour": int(key[1])} for key in members[:8]
                ],
            }
        )

    return {
        "status": "ok",
        "algorithm": "KMeans (k-means++, n_init=10, random_state=42)",
        "n_samples": len(keys),
        "n_clusters": k,
        "features": features,
        "silhouette_score": None if silhouette is None else round(silhouette, 4),
        "clusters": cluster_payload,
        "note": "Clusters describe weekday × hour operating profiles built from observed queue conditions.",
    }


# --------------------------------------------------------------------------- #
# combined evaluation payload
# --------------------------------------------------------------------------- #
def evaluation_report(db: Session, include_demo: bool = True) -> dict[str, Any]:
    wait = load_artifact("wait")
    return {
        "generated_at": iso(utcnow()),
        "include_demo": include_demo,
        "population_note": "demo+real rows" if include_demo else "real rows only",
        "wait_model": {
            "artifact": None if wait is None else {key: wait.get(key) for key in ("model_name", "version", "trained_at", "n_train", "n_test")},
            "metrics": {} if wait is None else wait.get("metrics", {}),
            "status": wait_model_status(db),
        },
        "crowd_classification": crowd_classification(db, include_demo),
        "operating_patterns": operating_patterns(db, include_demo),
        "limitations": [
            "Metrics describe this dataset only; they are not a guarantee on future days.",
            "Demo data is synthetic: metrics on demo data validate the pipeline, not the real canteen.",
            "Confidence intervals use the residual spread of the test window.",
        ],
    }
