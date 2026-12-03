# CanteenPulse — API Contract v1

Base URL: `http://<host>:8000/api/v1` · OpenAPI: `/docs` (Swagger UI) and `/openapi.json`.

## 0. Conventions

* All bodies `application/json` (CSV upload: `multipart/form-data`).
* Timestamps ISO-8601 UTC (`2026-11-16T12:30:00Z`).
* Success = resource object(s) as documented. **Errors** always use one envelope:

```json
{ "error": { "code": 422, "message": "Validation failed", "details": [ ... ] } }
```

* Status codes used: `200` ok, `201` created, `204` deleted, `400` bad request/domain rule,
  `401` unauthenticated, `403` authenticated but not permitted, `404` missing, `409` conflict,
  `422` schema validation.
* Auth header: `Authorization: Bearer <jwt>`.

| Role | Can |
|---|---|
| guest (no token) | queue current/best-times, menu, public history |
| student | + own profile, student analytics |
| admin | + all writes, ML training, CSV import/export, audit log |

## 1. Auth

### `POST /auth/register` → 201
```json
{ "email": "a@b.edu", "password": "min8chars", "full_name": "Asha", "role": "admin|student" }
```
`role` defaults to `student`; creating an `admin` requires an existing admin token **or** the
`ALLOW_OPEN_ADMIN_REGISTRATION` flag (default true in dev only).

Response: `{ "id", "email", "full_name", "role", "is_active", "created_at" }`

### `POST /auth/login` → 200
`{ "email", "password" }` → `{ "access_token", "token_type": "bearer", "expires_in": 7200, "user": {...} }`

### `GET /auth/me` (auth) → user object.

## 2. Dashboard

### `GET /dashboard/summary?canteen_id=1`
```json
{
  "generated_at": "...",
  "canteen": {"id": 1, "name": "Main Canteen"},
  "queue": {"queue_length": 14, "observed_at": "...", "is_stale": false,
            "crowd_level": "moderate", "predicted_wait_minutes": 6.4,
            "model": {"name": "decision_tree_cart", "version": "...", "is_fallback": false}},
  "today": {"observations": 32, "avg_wait_minutes": 5.9, "sales_portions": 410,
            "sales_revenue": 24600.0, "waste_pct": 6.2, "prepared_portions": 470},
  "next_meal": {"meal_period": "dinner", "date": "2026-11-16",
                "predicted_portions": 430, "items": [ ... ]},
  "alerts": [ {"level": "warning", "message": "No queue observation in the last 45 minutes"} ],
  "data_source": {"include_demo": true, "demo_rows": 18432, "real_rows": 0}
}
```

## 3. Queue

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/queue/current?canteen_id=1` | public | latest observation + prediction + freshness |
| POST | `/queue/observations` | admin | create observation (manual entry) |
| POST | `/queue/predict` | public | stateless prediction from supplied conditions |
| GET | `/queue/history?days=7&canteen_id=1` | public | hourly aggregates |
| GET | `/queue/best-times?canteen_id=1` | public | quietest upcoming windows |
| POST | `/queue/service-records` | admin | arrival/service timing record |
| GET | `/queue/stats?days=30` | public | avg/median wait + distribution |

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
`remaining_wait_minutes` is optional and only set when a supervisor actually measured how long
the tail of the queue waited (it becomes the training label). `source` ∈
`manual|sensor|import|demo`. Response 201 with the stored row incl. `id`, `is_demo:false`.

**POST `/queue/predict`**
```json
{ "canteen_id": 1, "queue_length": 18, "active_counters": 3, "available_staff": 5,
  "recent_avg_service_time_sec": 42.5, "order_complexity": "mixed",
  "meal_period": "lunch", "at_time": "2026-11-16T12:30:00Z" }
```
→
```json
{ "estimated_remaining_wait_seconds": 384, "estimated_remaining_wait_minutes": 6.4,
  "confidence_lower_seconds": 300, "confidence_upper_seconds": 470,
  "crowd_level": "moderate", "label_rule": "wait<300s low; <600s moderate; else high",
  "model_name": "decision_tree_cart", "model_version": "2026-11-16T09:15:00Z",
  "is_fallback": false, "n_training_samples": 1536,
  "prediction_timestamp": "...", "inputs_echo": { ... } }
```

**GET `/queue/current`** → observation block (may be `null`) + same prediction fields +
`recommended_visit` + `is_stale` + `stale_after_minutes`.

## 4. Meals, sales, preparation, waste

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/meals?canteen_id=1&meal_period=lunch&available_only=true` | public | menu for a meal period |
| POST | `/meals` | admin | create food item (+ menu entry for date/period optional) |
| PUT | `/meals/{meal_id}` | admin | update item/menu availability & price |
| GET | `/meals/{meal_id}` | public | detail |
| POST | `/sales` | admin | record sold quantity for item/date/period |
| GET | `/sales/history?days=14` | admin | daily per-item rows + aggregates |
| POST | `/preparation` | admin | quantity prepared |
| POST | `/waste` | admin | leftovers / discarded / donated |
| GET | `/waste/analytics?days=30` | admin | waste %, surplus, item breakdown |
| POST | `/demand/predict` | admin | next-period forecast |
| GET | `/demand/history?days=14` | admin | forecast vs actual vs prepared |

**POST `/waste`** body: `{"canteen_id", "food_item_id", "date", "meal_period",
"quantity_leftover", "quantity_discarded", "quantity_donated"}`.
Rule: `discarded ≤ leftover`; response includes computed `waste_pct_of_prepared`.

**POST `/demand/predict`** body `{"canteen_id":1, "date":"2026-11-17", "meal_period":"lunch"}`
→
```json
{ "meal_period": "lunch", "date": "2026-11-17",
  "items": [ {"food_item_id": 2, "food_item_name": "Veg Biryani",
              "predicted_portions": 78, "baseline_portions": 71,
              "method": "decision_tree_regressor", "is_fallback": false,
              "stockout_days_last_14": 2, "recommended_prepare": 82,
              "confidence_lower": 64, "confidence_upper": 93} ],
  "total_predicted_portions": 430, "model_version": "...", "note": "Recommendations are advisory; nothing is changed automatically." }
```

## 5. Analytics & statistics

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/analytics/descriptive?dataset=waits` | admin | n, mean, median, mode, var, sd, quartiles, outliers |
| GET | `/analytics/correlation?dataset=waits\|sales` | admin | Pearson matrix + p-values |
| GET | `/analytics/inference?phase_field=operational_phase` | admin | point estimate, CI, test, p-value, interpretation |
| GET | `/analytics/patterns` | admin | KMeans clusters + silhouette + descriptions |
| GET | `/analytics/data-quality?dataset=all` | admin | missing, duplicates, range/timestamp violations, outliers |
| GET | `/analytics/export?dataset=queue|sales|waste&format=csv` | admin | CSV download |

`dataset` values: `waits` (service records' total wait), `queue` (observation queue lengths),
`sales` (sold quantities).

## 6. Machine learning

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/ml/status` | public | availability, sample counts, artefact versions, fallback state |
| GET | `/ml/evaluation` | admin | per-model train/test metrics, baseline comparison, limitations |
| POST | `/ml/train?model=wait\|demand\|all` | admin | synchronous training, returns the new evaluation block |
| GET | `/ml/predictions?limit=50` | admin | prediction history from DB |
| GET | `/ml/models` | admin | artefact registry |

## 7. Data management

| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/data/import?kind=queue_observations` | admin | CSV upload, dry-run flag, row-level errors |
| GET | `/data/templates/{kind}` | admin | CSV template with header only |
| GET | `/data/export/{kind}` | admin | CSV of the table (respects `include_demo`) |
| DELETE | `/data/demo` | admin | delete all `is_demo=true` rows (never real rows) |

`kind` ∈ `queue_observations | service_records | food_preparation | meal_sales | food_waste`.

## 8. Audit & health

`GET /audit?limit=100` (admin) → `{items:[{id,user_email,action,entity,entity_id,details,created_at}], total}`
`GET /health` → `{"status":"ok","app":"CanteenPulse API","version":"1.0.0"}`
`GET /api/v1/health/ready` → `{"status":"ready","database":true,"wait_model":{...},"demand_model":{...}}`
