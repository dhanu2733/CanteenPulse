# CanteenPulse — API documentation

Base URL: `http://<host>:8000/api/v1`
Interactive docs: `/docs` (Swagger UI) · `/redoc` · machine-readable `/openapi.json`

## Conventions

* JSON request/response bodies; CSV upload uses `multipart/form-data`.
* Timestamps are ISO-8601 UTC (`2026-11-16T12:30:00Z`).
* Errors always use one envelope:

```json
{ "error": { "code": 400, "message": "quantity_sold (60) cannot exceed quantity_prepared (50) …", "details": null } }
```

* Authentication: `Authorization: Bearer <jwt>` only where an endpoint requires it.
* Roles: guest (no token), `student`, `admin`.
* Read endpoints that aggregate stored rows accept `include_demo=true|false` (default true) so
  demo and real data are never silently mixed; the same flag exists on `/dashboard/summary`,
  `/ml/evaluation` and `/ml/retrain`.

## 1. Authentication

### `POST /auth/register` → 201

```json
{ "email": "asha@campus.edu", "password": "S3curePass!", "full_name": "Asha Rao", "role": "student" }
```

`role` defaults to `student`. Creating an `admin` requires an existing admin token unless
`ALLOW_OPEN_ADMIN_REGISTRATION=true` (development default; `false` in compose).

### `POST /auth/login` → 200

```json
{ "email": "admin@campus.edu", "password": "Admin@12345" }
```

```json
{
  "access_token": "eyJhbGciOi…",
  "token_type": "bearer",
  "expires_in": 7200,
  "user": { "id": 1, "email": "admin@campus.edu", "full_name": "Canteen Administrator",
            "role": "admin", "is_active": true, "created_at": "…" }
}
```

`GET /auth/me` returns the current user object.

## 2. Dashboard

`GET /dashboard/summary?canteen_id=1&include_demo=true` — current queue block, today's operations,
next-meal forecast, alerts and the demo/real row counts. Everything is computed per request.

## 3. Queue

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/queue/current?canteen_id=1` | public | latest observation + prediction + freshness |
| POST | `/queue/observations` | admin | record conditions (`source` defaults to `manual`) |
| POST | `/queue/predict` | public | stateless wait estimate for supplied conditions |
| GET | `/queue/history?days=7` | public | hourly + daily aggregates |
| GET | `/queue/best-times?days=14&limit=3` | public | quietest upcoming windows |
| POST | `/queue/service-records` | admin | arrival/service timings (`operational_phase` before/after) |
| GET | `/queue/stats?days=30` | public | waiting-time distribution, mean/median/p90, by meal period |

**POST `/queue/observations`**

```json
{
  "canteen_id": 1, "observed_at": "2026-11-16T12:30:00Z",
  "queue_length": 18, "active_counters": 3, "available_staff": 5,
  "recent_avg_service_time_sec": 42.5, "order_complexity": "mixed",
  "meal_period": "lunch", "remaining_wait_minutes": 7.5,
  "source": "manual", "notes": "lunch rush"
}
```

`remaining_wait_minutes` is optional and must only be set when someone actually measured how long
the tail of the queue waited — it becomes the training label. Response 201 includes `id`,
`remaining_wait_seconds`, `is_demo: false`.

**POST `/queue/predict`**

```json
{ "canteen_id": 1, "queue_length": 18, "active_counters": 3, "available_staff": 5,
  "recent_avg_service_time_sec": 42.5, "order_complexity": "mixed",
  "meal_period": "lunch", "at_time": "2026-11-16T12:30:00Z" }
```

```json
{ "estimated_remaining_wait_seconds": 384, "estimated_remaining_wait_minutes": 6.4,
  "confidence_lower_seconds": 300, "confidence_upper_seconds": 470,
  "crowd_level": "moderate",
  "label_rule": "remaining wait < 300s -> 'low'; < 600s -> 'moderate'; otherwise 'high'",
  "model_name": "linear_regression", "model_version": "20261116T155246Z",
  "is_fallback": false, "n_training_samples": 521,
  "prediction_timestamp": "…", "inputs_echo": { "queue_length": 18, "features": { } } }
```

When no artefact exists the same shape is returned with `model_name="queueing_formula"`,
`model_version="baseline-formula-v1"`, `is_fallback=true` and an `explanation` string.

**GET `/queue/current`** adds `observation` (nullable), `prediction` (nullable), `is_stale`,
`age_minutes`, `stale_after_minutes`, `recommended_visit` and `source_notice`.

## 4. Meals, sales, preparation and waste

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/meals?canteen_id=1&date=&meal_period=lunch&available_only=false` | public | menu for a date/period |
| POST | `/meals` | admin | create a food item (optionally publishing menu rows) |
| PUT | `/meals/{meal_id}` | admin | update item; menu changes need `date` + `meal_period` |
| GET | `/meals/{meal_id}` | public | item detail with menu entries |
| POST | `/preparation` | admin | `quantity_prepared` for item/date/period |
| POST | `/sales` | admin | `quantity_sold` (cannot exceed preparation) |
| GET | `/sales/history?days=14` | admin | per-item rows + daily totals |
| POST | `/demand/predict` | admin | next-period forecast per item |
| GET | `/demand/history?days=14` | admin | actual vs prepared/leftover/discarded + stored forecasts |
| POST | `/waste` | admin | leftover / discarded / donated |
| GET | `/waste/analytics?days=30` | admin | waste %, surplus, item breakdown, recommendations |

**POST `/waste`** — `discarded + donated ≤ leftover` (422 otherwise); the response includes
`waste_pct_of_prepared` and `potential_surplus`.

**POST `/demand/predict`**

```json
{ "canteen_id": 1, "date": "2026-11-17", "meal_period": "lunch" }
```

```json
{ "canteen_id": 1, "date": "2026-11-17", "meal_period": "lunch",
  "items": [ { "food_item_id": 2, "food_item_name": "Paneer Butter Masala",
               "predicted_portions": 78, "baseline_portions": 71,
               "method": "decision_tree_regressor", "is_fallback": false,
               "stockout_days_last_14": 2, "recommended_prepare": 82,
               "confidence_lower": 64, "confidence_upper": 93 } ],
  "total_predicted_portions": 430, "model_version": "…", "is_fallback": false,
  "note": "Recommendations are advisory: nothing is changed automatically. …" }
```

## 5. Analytics and statistics

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/analytics/descriptive?dataset=waits\|queue\|sales` | admin | n, mean, median, mode, variance, SD, quartiles, skew, outliers, 95 % CI of the mean |
| GET | `/analytics/correlation` | admin | Pearson matrix + p-values over labelled observations |
| GET | `/analytics/inference` | admin | Welch before/after test, CI of the difference, p-value, Mann-Whitney robustness, limitations |
| GET | `/analytics/patterns?n_clusters=3` | admin | K-means profiles + silhouette |
| GET | `/analytics/data-quality` | admin | range/timestamp/duplicate/accounting checks with counts |
| GET | `/analytics/export?dataset=queue\|sales\|waste` | admin | CSV download |

`/analytics/inference` returns `status: "insufficient_data"` with an explanation when the `before`
or `after` group has fewer than two records — it never fabricates a test result.

## 6. Machine learning

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/ml/status` | public | availability, sample counts, versions, fallback state |
| GET | `/ml/evaluation` | admin | wait metrics, crowd classification, K-means patterns, limitations; accepts `include_demo` |
| POST | `/ml/train?model=wait\|demand\|all` | admin | synchronous training, returns the new evaluation block |
| GET | `/ml/predictions?limit=50` | admin | stored prediction history |
| GET | `/ml/models` | admin | artefact registry (files + versions) |
| POST | `/ml/retrain` | admin | one retraining pass, recorded in the run log (409 if a run is in flight); accepts `include_demo` |
| GET | `/ml/training-runs?limit=25` | admin | run history + `schedule` block |

`GET /ml/status` also returns a `retraining` block: `enabled`, `configured`, `interval_hours`,
`next_run_at`, `running_now`.

**Retraining run** (`POST /ml/retrain` and each row of `GET /ml/training-runs`)

```json
{ "id": 2, "model": "wait", "trigger": "scheduled", "status": "trained",
  "include_demo": true, "started_at": "2026-11-17T17:01:15Z", "finished_at": "…",
  "duration_seconds": 0.016, "n_samples": 521, "n_train": 416, "n_test": 105,
  "selected_model": "linear_regression", "model_version": "20261117T170115Z",
  "beat_baseline": true, "message": "linear_regression beat the historical-mean baseline …",
  "error": null, "metrics": { "models": { }, "baseline_model": "historical_mean_baseline" } }
```

`status` is one of `running`, `trained`, `baseline_kept`, `insufficient_data`, `failed`; `busy` means
a second trigger arrived while a run was executing (the manual endpoint answers 409). A run that keeps
the baseline or finds too little data still records its message, so the log never implies training that
 did not happen. `GET /ml/training-runs` adds `schedule`:

```json
{ "enabled": true, "configured": true, "interval_hours": 24.0,
  "next_run_at": "2026-11-18T17:01:51Z", "running_now": false, "job_id": "wait_model_retrain" }
```

## 7. Data management

`kind` ∈ `queue_observations | service_records | food_preparation | meal_sales | food_waste`

| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/data/import?kind=…&dry_run=false&is_demo=false` | admin | multipart CSV; row-level validation errors with line numbers |
| GET | `/data/templates/{kind}` | admin | header-only CSV template |
| GET | `/data/export/{kind}?include_demo=true` | admin | CSV export |
| DELETE | `/data/demo` | admin | delete rows flagged `is_demo=true` only |

Import is upsert-based on each dataset's natural key, so re-importing a corrected file does not
duplicate rows.

## 8. Audit and health

* `GET /audit?limit=100` (admin) → `{ "items": [ { "id", "user_email", "action", "entity",
  "entity_id", "details", "ip_address", "created_at" } ], "total" }`
* `GET /health` → `{ "status": "ok", "app": "CanteenPulse API", "version": "1.0.0", "environment": "development" }`
* `GET /api/v1/health/ready` → `{ "status": "ready", "database": true, "wait_model": { … }, "demand_model": { … } }`

## 9. Rate/size limits and validation

* Request bodies are validated with Pydantic; implausible values are rejected
  (e.g. negative queue length, counters above staffing by more than 5, waits over 4 hours,
  timestamps in the future).
* CSV uploads are capped at 5 MB and must be UTF-8.
* CORS origins come from configuration; wildcards are not used in production.
