# CanteenPulse — Project Plan

**Predictive Campus Canteen Intelligence Platform** for queue-time forecasting, meal demand prediction and food-waste reduction.

| Item | Value |
|---|---|
| Version | 1.0.0 |
| Status | Implemented — see `DEVELOPMENT_STATUS.md` |
| Owner | Principal Architect (autonomous engineering team) |
| Repository | `CanteenPulse/` |

---

## 1. Problem statement

Two operational failures repeat every day in campus canteens:

1. **Students cannot tell how long they will wait.** Queue length, counter staffing and order
   complexity interact non-linearly, so "is it busy?" is answered by walking to the canteen.
2. **Operators cannot tell how much food to prepare.** Without a demand estimate they either
   stock out (lost sales, unhappy students) or over-prepare (food waste, cost, waste-disposal
   burden).

CanteenPulse centralises the operational data that already exists at the counter, then adds
statistics and machine learning on top of it to produce **actionable predictions with explicit
uncertainty, provenance and fallbacks**.

## 2. Objectives

| ID | Objective | Delivered by |
|---|---|---|
| O1 | Predict remaining waiting time from live queue conditions | `backend/app/services/ml_service.py` (`QueueWaitModel`) |
| O2 | Classify crowd level (low / moderate / high) with a documented label rule | `CrowdClassifier` (kNN, Decision Tree, Logistic Regression) |
| O3 | Recommend less-crowded visiting windows | `services/queue_service.py::best_times` |
| O4 | Forecast per-item meal demand for the next meal period | `DemandForecaster` |
| O5 | Detect potential surplus without conflating it with discarded food | `services/waste_service.py` |
| O6 | Report real food-waste analytics (prepared / sold / leftover / discarded / donated) | `/waste/analytics`, dashboard |
| O7 | Demonstrate DSA04 Units I–V with real, executable code and real metrics | `documentation/DSA04_mapping.md`, `data_science/` |
| O8 | Give students an Android client that never contains models or credentials | `android/CanteenPulseStudent/` |

## 3. Scope

**In scope (delivered):** FastAPI backend with JWT auth + RBAC, SQLAlchemy models for 11 related
tables, Alembic migration, ML training/evaluation/prediction pipeline with chronological
splits and baselines, statistics module (descriptive + inferential), Streamlit administrator
dashboard with 8 pages wired to the API only, Kotlin/Compose student app source, pytest suite,
synthetic demo seeding, CSV templates, documentation.

**Explicitly out of scope:** payment processing, push notifications, multi-tenant SaaS billing,
live IoT sensors (the platform accepts *manually entered* observations and CSV imports; the API
records `source` so manual data is never presented as sensor data), and training an Android APK
in this environment (no JDK/Android SDK on the build host — see Limitations).

## 4. Agent responsibilities and interfaces

The team is executed sequentially but each workstream owns disjoint files and a single shared
contract (`API_CONTRACT.md` + `DATABASE_DESIGN.md`). No agent may change the contract
unilaterally.

| Agent | Owned files | Contract obligations |
|---|---|---|
| A1 Architect / Coordinator | root docs, `backend/app/main.py`, `backend/app/core/*` | owns API contract, integration review |
| A2 Data Science / ML | `data_science/**`, `backend/app/services/ml_service.py`, `statistics_service.py` | consumes ORM read models only; never writes to DB tables it does not own |
| A3 Backend / Database | `backend/app/models`, `schemas`, `api`, `database`, `migrations`, `scripts/seed_demo.py` | serves contract exactly; validates all input |
| A4 Web / UI-UX | `admin_dashboard/**` | HTTP only — no DB imports |
| A5 Android | `android/**` | HTTP only — no models, no DB, no secrets |
| A6 QA / Security | `backend/tests/**`, `data_science/tests` (colocated), security review | may file contract defects, cannot edit feature code silently |

## 5. Phases (all completed unless marked)

1. **Repository inspection & architecture** — environment probed (Python 3.11.9, Node 24, no JDK,
   23 GB free), architecture + contracts written. ✅
2. **Database & backend** — schema, migration, auth, validation, routes, seed. ✅
3. **Data science** — preprocessing, EDA, statistics, baseline + trained models, evaluation
   artefacts. ✅
4. **Web dashboard** — 8 pages, API-only. ✅
5. **Android app** — 6 screens, Retrofit/Coroutines/ViewModel, configurable base URL. ✅ (source);
   APK build not possible on this host. ⚠️
6. **Integration** — dashboard → API → DB → ML → Android DTO parity verified by tests. ✅
7. **QA & security** — pytest suite executed, results recorded in `documentation/testing_report.md`. ✅
8. **Delivery** — docs, demo instructions, final report. ✅

## 6. Engineering decisions (and why)

| Decision | Rationale |
|---|---|
| PBKDF2-HMAC-SHA256 (200k iterations, stdlib `hashlib`) instead of bcrypt | zero binary-dependency/version breakage across Windows hosts; OWASP-acceptable, salted, constant-time compare |
| JWT (PyJWT) bearer tokens, role claim in DB + token | stateless API for both clients; role re-checked server-side on every admin call |
| SQLite default, PostgreSQL via `DATABASE_URL` | single SQLAlchemy model set, no dialect-specific SQL |
| Success bodies are typed resources; errors use one envelope `{"error": {...}}` | predictable clients without double-wrapping every payload |
| Crowd labels derived from **predicted wait thresholds** (documented), not hand-authored | avoids fabricated ground truth; the mapping rule is printed by the API |
| Model metrics always accompanied by sample counts and model version | prevents "invented performance" |
| Fallback = deterministic queueing formula (`L · s / c · complexity`) | works with 0 training rows and is explainable to operators |
| Streamlit router in `admin_dashboard/app.py` with `views/` modules | Streamlit's magic `pages/` folder cannot be login-gated globally; documented deviation |
| Demo data flagged with `is_demo` on every row + `source` field | demo and real data can never be silently mixed |

## 7. Acceptance criteria tracking

Tracked 1:1 in `DEVELOPMENT_STATUS.md` §6 against the Definition of Done.
