# CanteenPulse — Architecture

## 1. Context and goals

Campus canteens generate operational data every day — queue lengths, service timings, prepared and
sold portions — but rarely turn it into decisions. CanteenPulse centralises that data and adds
statistics and machine learning so that:

* students know **how long they will wait** and **when to come**;
* administrators know **how much to prepare** and **where waste happens**;
* the same numbers drive both clients, so there is no "dashboard truth" versus "app truth".

## 2. Component view

```
┌──────────────────────────┐        ┌──────────────────────────────┐
│ Android student app      │        │ Streamlit admin dashboard    │
│ Kotlin · Compose · M3    │        │ 8 pages · Plotly · requests  │
│ Retrofit · Coroutines    │        │ HTTP only                    │
│ ViewModel · Repository   │        │                              │
└────────────┬─────────────┘        └──────────────┬───────────────┘
             │ JSON over HTTP                      │ JSON over HTTP
             └───────────────┬──────────────────────┘
                             ▼
┌────────────────────────────────────────────────────────────────────┐
│ FastAPI application (backend/app)                                  │
│  api/v1 routers ──► services ──► SQLAlchemy ORM ──► database       │
│  dependencies: JWT bearer auth, RBAC, request-scoped session       │
│  error handling: one JSON envelope {"error": {code, message, ...}} │
└───────────────┬────────────────────────────┬───────────────────────┘
                ▼                            ▼
     SQLite (dev) / PostgreSQL 16     scikit-learn artefacts
     11 tables + Alembic              joblib pipeline + metrics JSON
                                             ▲
                                  data_science/ scripts & notebooks
```

## 3. Layer responsibilities

| Layer | Rules enforced in code |
|---|---|
| Clients (`admin_dashboard/`, `android/`) | HTTP only. No ORM import, no DB URL, no model artefact, no secret. Android base URL comes from `BuildConfig` / app settings. |
| Routers (`backend/app/api/v1`) | Translate HTTP → services. Pydantic validation, auth dependencies, status codes. No statistics or ML maths. |
| Services (`backend/app/services`) | Business rules, aggregation, inference, training. Accept a `Session` and plain values. |
| Models (`backend/app/models`) | SQLAlchemy 2.0 typed declarative, FKs, indexes, UTC timestamps. |
| Data science (`data_science/`) | Offline analysis and report generation over the same database; training is exposed through `/ml/train` and `scripts/train_models.py`. |

## 4. Request flow — student asks for the current queue

1. `GET /api/v1/queue/current` (public; a bearer token is optional).
2. `queue_service.current_status()` loads the newest `queue_observations` row for the canteen.
3. Age is computed; if older than `STALE_AFTER_MINUTES` (default 30) the payload sets
   `is_stale=true` and the app shows an outdated-data warning.
4. `ml_service.predict_wait()` returns a trained-model prediction **or** the documented queueing
   fallback, always with `model_name`, `model_version`, `is_fallback`, `n_training_samples`
   and an 80 % interval derived from the test residual spread.
5. `queue_service.best_times()` ranks half-hour windows from the last 14 days of observations.
6. The response includes `crowd_level`, the exact `label_rule`, `source_notice` and
   `stale_after_minutes`. Nothing claims to be live sensor data.

## 5. Data model (summary)

`users`, `canteens`, `food_items`, `menus`, `queue_observations`, `service_records`,
`food_preparation`, `meal_sales`, `food_waste`, `prediction_history`, `audit_logs`.
See [database_schema.md](database_schema.md).

Two distinct wait quantities are deliberately separated:

* `service_records`: **historical total wait** = `service_start_at − arrived_at`;
* `queue_observations.remaining_wait_seconds`: **forward wait measured at that snapshot**, the only
  regression target for remaining-wait prediction.

## 6. Machine learning design

```
queue_observations (labelled) ─► feature builder ─► chronological 80/20 ─► LinearRegression
                                                          │                DecisionTree(CART)
                                                          │                historical-mean baseline
                                                          ▼
                                              metrics: MAE, RMSE, R²
                                                          ▼
                                    promote only if test MAE < baseline MAE
                                                          ▼
                                artefact: joblib pipeline + version + metrics JSON
```

* **No leakage:** features are available at prediction time; scalers are fitted inside the sklearn
  `Pipeline` on training rows only.
* **Chronological split:** the test window is strictly later than the training window.
* **Baseline comparison:** always evaluated; a model that cannot beat it is not promoted.
* **Fallback:** `queue_length × recent_service_time × complexity ÷ effective_counters`, with
  diminishing returns for spare staff. Explicitly flagged `is_fallback=true`.
* **Demand:** one model per (food item, meal period); lag-1/lag-2 plus 3- and 7-day rolling means;
  stock-out days reported because sales understate demand then.
* **Crowd classification:** labels derived from measured waits by the documented threshold rule;
  appended `label_provenance`/`circularity_note` so no one mistakes it for human ground truth.
* **Clustering:** K-means over weekday × hour operating profiles, silhouette reported.

## 7. Authentication and authorisation

| Endpoint class | Access |
|---|---|
| `GET /queue/current`, `/queue/history`, `/queue/best-times`, `/queue/stats`, `GET /meals`, `GET /health*`, `GET /ml/status` | public (guest + student) |
| `POST /queue/predict` | public (logged-in user recorded in prediction history when a token is sent) |
| All writes (`/queue/observations`, `/queue/service-records`, `/meals` POST/PUT, `/sales`, `/preparation`, `/waste`, `/demand/*`), `/ml/train`, `/ml/evaluation`, `/analytics/*`, `/data/*`, `/audit` | administrator only |

* Passwords: PBKDF2-HMAC-SHA256, 200 000 iterations, per-user salt, constant-time compare
  (`app/core/security.py`) — stdlib only, no native build dependency.
* Tokens: JWT HS256 with `sub`, `role`, `exp`; the user row is re-read on every request so
  deactivation takes effect immediately.
* Failed logins and every administrative mutation are written to `audit_logs`.
* CORS is restricted to `CORS_ORIGINS` (default the local Streamlit origins).

## 8. Error contract

Every failure returns:

```json
{ "error": { "code": 422, "message": "Validation failed", "details": [ ... ] } }
```

* `400` domain rule broken (e.g. sales > prepared, discarded > leftover),
* `401` missing/invalid token, `403` authenticated but not an admin,
* `404` unknown entity, `409` duplicate (email, food item name),
* `422` schema validation.

## 9. Data integrity rules

1. `quantity_sold ≤ quantity_prepared`; `sold + leftover ≤ prepared` for the same item/date/period.
2. `discarded + donated ≤ leftover`; leftover is never counted as waste.
3. `remaining_wait_seconds` is the only regression label; historical waits never enter it.
4. Observations may not be timestamped more than 5 minutes in the future.
5. Demo rows carry `is_demo=true`; deletion filters on that flag only.
6. Money uses `Numeric(10,2)`; timestamps are UTC.

## 10. Deployment topology

| Component | Development | Production |
|---|---|---|
| API | `uvicorn app.main:app --reload` (:8000) | container, 2+ workers behind TLS |
| DB | SQLite file | PostgreSQL 16 (`docker-compose.yml`) |
| Dashboard | `streamlit run admin_dashboard/app.py` (:8501) | container (:8501) |
| Models | `python scripts/train_models.py` | mounted artefact volume, scheduled retrain |
| Android | emulator `10.0.2.2:8000`, LAN IP for a device | HTTPS host from the Gradle build setting |

Health: `GET /health` (liveness), `GET /api/v1/health/ready` (database round-trip + model state).
