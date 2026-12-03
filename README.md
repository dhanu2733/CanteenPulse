# CanteenPulse

**A predictive campus canteen intelligence platform** — queue-time forecasting, meal-demand
prediction and food-waste reduction for students and canteen administrators.

CanteenPulse joins three things a campus canteen already produces but rarely uses together:

1. **Queue observations** entered by staff (people waiting, open counters, staff, service speed).
2. **Service timings** (arrival → service start → completion) for real waiting-time statistics.
3. **Meal operations** (prepared, sold, leftover, discarded, donated) for demand and waste analysis.

On top of that data it serves a **FastAPI backend** with trained models *and explicit baseline
fallbacks*, a **Streamlit administrator dashboard** and a **native Android student app**
(Kotlin + Jetpack Compose). Both clients talk to the API only — no database access, no models,
no credentials in the APK.

---

## 1. What it does

| Capability | Where |
|---|---|
| Remaining wait-time prediction + confidence band + crowd level | `POST /api/v1/queue/predict`, student Home/Queue |
| Current canteen conditions with freshness/staleness flags | `GET /api/v1/queue/current` |
| Quietest upcoming visiting windows | `GET /api/v1/queue/best-times` |
| Per-item meal-demand forecast with stock-out awareness | `POST /api/v1/demand/predict` |
| Food-waste analytics (discarded ≠ leftover) + advisory recommendations | `GET /api/v1/waste/analytics` |
| Descriptive + inferential statistics (CI, Welch t-test, p-values) | `GET /api/v1/analytics/*` |
| Model comparison with real test metrics and fallback state | `GET /api/v1/ml/status`, `/ml/evaluation` |
| Scheduled retraining with an admin-visible run log | `/api/v1/ml/retrain`, `/ml/training-runs`, ML page |
| CSV import/export with row-level validation and templates | `/api/v1/data/*` |
| Admin-only writes, JWT auth, RBAC, audit trail | `/api/v1/auth/*`, `/api/v1/audit` |

**Honesty rules baked into the code**

* A prediction is never presented as a sensor reading — observations carry `source` and freshness.
* Crowd labels are *derived* from measured waits by a documented rule, not invented ground truth.
* `is_demo=true` marks every synthetic row; demo and real data are never silently mixed.
* A model is promoted only when it beats the historical-mean baseline on a chronological test split.
* Leftover food is not waste; only discarded food is.

---

## 2. Architecture

```
 Android student app (Kotlin/Compose)     Streamlit admin dashboard
            │  REST/JSON                          │  REST/JSON
            └───────────────┬─────────────────────┘
                            ▼
                 FastAPI  /api/v1  (JWT + RBAC)
                 ├── routers: auth, queue, meals, sales,
                 │            waste, analytics, ml, data, audit
                 ├── services: queue, meal, demand, waste,
                 │            statistics, ml, dashboard, data
                 └── SQLAlchemy 2.0 ORM
                            │
        ┌───────────────────┴────────────────────┐
        ▼                                        ▼
  SQLite (dev) / PostgreSQL 16 (prod)     scikit-learn artefacts
  12 tables + Alembic migrations           (joblib + metrics JSON)
                                                 ▲
                                    data_science/ (Pandas, NumPy,
                                    SciPy, Matplotlib, notebooks)
```

Full detail: [`documentation/architecture.md`](documentation/architecture.md).

---

## 3. Quick start (local, SQLite)

```bash
# 1. environment
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. configuration (placeholders only — never commit .env)
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as JWT_SECRET

# 3. database + labelled demo data
python scripts/init_db.py
python scripts/seed_demo.py

# 4. API (http://localhost:8000/docs)
cd backend && uvicorn app.main:app --reload

# 5. dashboard, new terminal (http://localhost:8501)
streamlit run admin_dashboard/app.py
```

**Demo accounts** created by the seeder:

| Role | Email | Password |
|---|---|---|
| Administrator | `admin@campus.edu` | `Admin@12345` |
| Student | `student@campus.edu` | `Student@12345` |

Synthetic rows are flagged `is_demo=true`; queue observations also use `source="demo"`.
Delete them any time with `python scripts/seed_demo.py --clear` or `DELETE /api/v1/data/demo`.

### Android app

```bash
cd android/CanteenPulseStudent
# point the app at your backend (emulator default is 10.0.2.2:8000 = host machine)
echo "canteenpulse.apiBaseUrl=http://10.0.2.2:8000" > local.properties
```

Then open that folder in Android Studio and press Run. The first Gradle sync generates the Gradle
wrapper (8.9) — the wrapper JAR is a binary and is not committed, so `./gradlew` does not exist until
that sync has run once, and `sdk.dir` must point at your Android SDK.

The base URL is a Gradle setting (`canteenpulse.apiBaseUrl`) exported into `BuildConfig` and can
also be changed inside the app under **Profile → Backend connection**. No URL or secret is
hard-coded in production code.

---

## 4. Train and evaluate models

```bash
python scripts/train_models.py              # wait + demand models
python scripts/train_models.py --real-only  # ignore demo rows
python -m data_science.preprocessing.cleaning   # data-quality report + cleaned CSVs
python -m data_science.eda.eda                  # EDA figures + report
python -m data_science.statistics.report        # statistical report
python -m data_science.evaluation.report        # model report (documentation/ml_model_report.md)
```

Reports land in `data_science/reports/` (figures in `data_science/evaluation/figures/`).
Artefacts are written to `data_science/models/artifacts/` and are git-ignored build outputs.

---

## 5. Tests and verification

```bash
cd backend && python -m pytest tests -q          # 46 tests: auth, API, ML, stats, CSV, retraining, integration
cd .. && python scripts/verify_integration.py --base-url http://127.0.0.1:8011
```

`verify_integration.py` checks the live API and then executes **every dashboard page** through
`streamlit.testing.v1.AppTest` with a real admin login.

See [`documentation/testing_report.md`](documentation/testing_report.md) for what was executed and
what could not be executed on this machine.

---

## 6. Repository layout

```
CanteenPulse/
├── backend/
│   ├── app/
│   │   ├── api/v1/          # auth, dashboard, queue, meals, sales, waste, analytics, ml, data, audit
│   │   ├── core/            # settings, JWT/PBKDF2 security, constants, helpers
│   │   ├── database/        # engine/session, declarative base
│   │   ├── models/          # 11 SQLAlchemy tables
│   │   ├── schemas/         # Pydantic request/response contracts
│   │   ├── services/        # business logic, ML, statistics, CSV, dashboard
│   │   └── main.py          # FastAPI app, error envelope, CORS
│   ├── migrations/          # Alembic (0001_initial_schema)
│   ├── tests/               # pytest suite (46 tests)
│   ├── alembic.ini
│   └── Dockerfile
├── data_science/
│   ├── preprocessing/       # cleaning pipeline + quality report
│   ├── eda/                 # figures and findings
│   ├── statistics/          # statistical report
│   ├── evaluation/          # model report + figures
│   ├── models/              # artefact directory (generated)
│   ├── notebooks/           # 01_eda.ipynb, 02_statistics_and_ml.ipynb
│   └── datasets/            # data source notes + cleaned snapshots
├── admin_dashboard/         # Streamlit app: app.py, api_client.py, components/, views/ (8 pages)
├── android/CanteenPulseStudent/   # Kotlin + Compose student app
├── documentation/           # architecture, API, schema, dictionary, ML report, DSA04 map, testing
├── scripts/                 # init_db, seed_demo, train_models, export_templates, make_notebooks, verify
├── sample_data/templates/   # CSV templates + example rows for real data collection
├── .env.example
├── docker-compose.yml       # PostgreSQL + API + dashboard
└── requirements.txt
```

---

## 7. Documentation

| Document | Contents |
|---|---|
| [architecture.md](documentation/architecture.md) | components, request flow, ML and security design |
| [api_documentation.md](documentation/api_documentation.md) | endpoints, auth, payloads, errors |
| [database_schema.md](documentation/database_schema.md) | ER diagram, tables, integrity rules, migrations |
| [dataset_dictionary.md](documentation/dataset_dictionary.md) | every field and CSV column, demo labelling |
| [ml_model_report.md](documentation/ml_model_report.md) | measured metrics, baselines, limitations |
| [DSA04_mapping.md](documentation/DSA04_mapping.md) | syllabus unit → code/endpoint/feature mapping |
| [testing_report.md](documentation/testing_report.md) | commands run, results, gaps |
| [demo_guide.md](documentation/demo_guide.md) | scripted end-to-end demonstration |
| [real_data_collection.md](documentation/real_data_collection.md) | collecting and importing real canteen records over 3–4 weeks |
| [installation.md](documentation/installation.md) | prerequisites and setup for all three apps |

---

## 8. Known limitations

* **Demo data is synthetic.** Metrics on demo data validate the pipeline, not the real canteen.
  Collect 3–4 weeks of real records before trusting trained models.
* **Queue data is entered manually.** The API records `source` so manual observations are never
  shown as automated sensor readings; freshness and staleness are always displayed.
* **The Android app is source-complete but was not built on this host** — no JDK, Android SDK or
  Gradle distribution is installed here. The Compose/Retrofit/ViewModel code and its JVM unit test
  are included; build it in Android Studio.
* **Demand forecasting is per item and meal period** with small samples; many series fall back to
  historical means and say so in the response.
* **Crowd classification metrics measure rule reproduction**, not human crowd judgement, because
  the labels are derived from measured waits.
* SQLite is used for development; PostgreSQL is configured for deployment via `DATABASE_URL`
  (see `docker-compose.yml`). PostgreSQL was not started in this environment.
