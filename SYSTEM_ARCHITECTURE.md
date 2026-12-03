# CanteenPulse — System Architecture

## 1. Context

```
┌──────────────────────┐        ┌───────────────────────┐
│ Android student app  │        │ Streamlit admin UI    │
│ Kotlin + Compose     │        │ (browser)             │
│ Retrofit / Coroutines│        │ requests over HTTP    │
└──────────┬───────────┘        └──────────┬────────────┘
           │ HTTPS / JSON                  │ HTTP / JSON
           └──────────────┬────────────────┘
                          ▼
              ┌───────────────────────────┐
              │ FastAPI application       │
              │  api/v1 routers           │
              │  ├─ auth  (JWT + RBAC)    │
              │  ├─ queue / meals / sales │
              │  ├─ waste / analytics     │
              │  ├─ ml (status/train)     │
              │  └─ data (CSV in/out)     │
              │ services/  (business)     │
              │ schemas/   (Pydantic)     │
              └───────┬───────────┬───────┘
                      │           │
      SQLAlchemy ORM  │           │  in-process function calls
                      ▼           ▼
        ┌──────────────────┐  ┌────────────────────────────┐
        │ Database         │  │ ML / Statistics services   │
        │ SQLite (dev)     │  │  ml_service.py             │
        │ PostgreSQL (prod)│  │  statistics_service.py     │
        │ 11 tables        │  │  artifacts: joblib + JSON  │
        └──────────────────┘  └────────────────────────────┘
                      ▲                       │
                      │ nightly/CLI training  │
              ┌───────┴───────────────────────▼───────┐
              │ data_science/ (Pandas, NumPy, SciPy,  │
              │ scikit-learn, Matplotlib, Jupyter)    │
              └───────────────────────────────────────┘
```

## 2. Layer responsibilities

| Layer | Rule |
|---|---|
| **Clients** (Android, Streamlit) | HTTP only. No ORM import, no model artifact, no DB URL, no secret. Android base URL is a build-config value, not hardcoded in production code. |
| **API routers** (`app/api/v1`) | Translate HTTP → service calls. Validate with Pydantic schemas. Enforce auth/role via dependencies. No ML or statistics maths. |
| **Services** (`app/services`) | Business logic, aggregation, ML inference, statistics. Take a `Session` and plain values; return dicts/Pydantic models. |
| **Models** (`app/models`) | SQLAlchemy 2.0 declarative, typed `Mapped[...]`, FKs + indexes + timestamps. |
| **Data science** (`data_science`) | Offline analysis, training scripts, notebooks, reports. Reads the DB read-only through the same ORM; never bypasses the API contract for writes. |

## 3. Request flow — student asks for the current queue

1. `GET /api/v1/queue/current?canteen_id=1`
2. Router resolves optional bearer token (guest allowed for this public read).
3. `queue_service.current_status()` loads the newest `queue_observations` row.
4. If no observation is newer than `stale_after_minutes` (default 30) the response carries
   `is_stale=true` and the client renders a freshness warning — the API never claims live data.
5. `ml_service.predict_wait()` returns a trained-model prediction **or** the documented baseline
   fallback, with `model_version`, `is_fallback`, `confidence_lower/upper`.
6. `queue_service.best_times()` derives the three quietest upcoming half-hour windows from the
   last 14 days of observations.
7. Response also carries `crowd_level`, `label_rule` and `prediction_timestamp`.

## 4. Authentication & authorisation

* `POST /auth/register` → PBKDF2-SHA256 hash (`salt$iterations$hash`), role default `student`.
* `POST /auth/login` → JWT `HS256`, claims `sub` (user id), `role`, `exp`.
* `get_current_user` decodes the token **and re-reads the user row** (revocation works even
  before expiry).
* `require_admin` dependency guards every mutating operational endpoint, `/ml/train`,
  `/data/import`, and the audit trail.
* Public reads: `/queue/current`, `/queue/best-times`, `/meals` (menu), `/health`.
* CORS is limited to `CORS_ORIGINS` (comma separated, default localhost Streamlit).
* Failed logins are recorded in `audit_logs` with action `auth.login_failed`.

## 5. Machine-learning architecture

```
Training (offline / POST /ml/train)
  queue_observations ──► feature builder ──► chronological split 80/20 ──► LinearRegression
                                     └────► DecisionTreeRegressor      ──► metrics
                                     └────► historical-mean baseline
  meal_sales + preparations ──► lag/rolling features ──► per-item models + baseline
  hourly aggregates ──► KMeans (silhouette) ──► operating patterns
Artefacts: data_science/models/artifacts/<name>_v<version>.joblib + <name>_meta.json
```

* **No leakage:** every feature is available *at prediction time*. Labels for the wait model are
  `remaining_wait_seconds`, captured in the separate queue-observation dataset — never
  `service_start − arrival` from other customers' records.
* **Chronological split** — the test set is strictly later in time than train.
* **Scalers/encoders fit on train only**, inside the pipeline.
* **Fallback** when `n_samples < 30` or artefact missing: queueing formula, flagged
  `is_fallback=true`, `model_version="baseline-formula-v1"`.
* **Retraining** is idempotent, versioned by timestamp and never auto-promotes a model whose test
  R² is worse than the baseline.

## 6. Data integrity rules

1. `remaining_wait_minutes` recorded on an observation is the *future* wait observed for that
   snapshot; historical `service_records` waits are a different quantity and are never mixed in.
2. Leftovers (`food_waste.quantity_leftover`) ≠ discarded (`quantity_discarded`).
3. `quantity_prepared ≥ quantity_sold` is enforced by a validation rule on write.
4. Demo rows carry `is_demo=true`; analytics endpoints accept `include_demo` (default true in dev,
   and the response always states which population was used).
5. All money as `Numeric(10,2)`; all timestamps timezone-aware UTC.

## 7. Deployment topology

| Component | Dev | Prod |
|---|---|---|
| API | `uvicorn app.main:app --reload` on :8000 | container, 2+ workers behind TLS |
| DB | SQLite file | PostgreSQL 16 (`docker-compose.yml` service) |
| Dashboard | `streamlit run admin_dashboard/app.py` on :8501 | container on :8501 |
| Models | train on demand / CLI | volume-mounted artefacts, retrain job |
| Android | emulator `10.0.2.2:8000` or LAN IP | HTTPS host from build config |

Health: `GET /health` (liveness) and `GET /api/v1/health/ready` (DB round-trip + model status).
