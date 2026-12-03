# CanteenPulse — Testing report

All results below were produced by executing the commands in this environment. Nothing is reported
as passing without a run, and anything that could not be executed is listed as such.

Environment: Windows 11, Python 3.11.9 virtual environment, SQLite development database,
no JDK / Android SDK / Gradle installation.

---

## 1. Backend automated tests (pytest)

```bash
cd backend
python -m pytest tests -q
```

**Result: 42 passed, 0 failed** (≈20 s; 46 after the retraining tests were added — see §8), 2 warnings (a Starlette `BlockingPortal` deprecation from
the test client and a joblib core-count warning — neither affects behaviour).

| File | Tests | What is covered |
|---|---|---|
| `test_auth.py` | 7 | registration, duplicate email (409), short password envelope (422), wrong password (401), guest/student rejected from admin writes (401/403), invalid token, failed-login audit |
| `test_queue.py` | 6 | empty current status, admin observation → public read, validation rules (negative queue, implausible staffing, future timestamp), measurement label seconds, stateless prediction fields, history/best-times aggregation, service-record chronology |
| `test_meals_sales_waste.py` | 6 | menu creation/listing, duplicate item (409), menu update rules, sales > preparation (400), waste accounting (422/201), waste analytics totals, demand forecast fallback labelling, sales history auth |
| `test_statistics.py` | 5 | empty descriptive report, inference `insufficient_data` path, Welch test statistic/CI/interpretation/limitations, descriptive + correlation on inserted observations, patterns insufficient-data path |
| `test_ml.py` | 5 | fallback before training, insufficient-data training keeps fallback, real training metrics and served model, evaluation crowd classification/patterns, admin-only training |
| `test_data_management.py` | 7 | templates, queue CSV import, row-level errors, missing header (400), dry run writes nothing, export + demo deletion, data-quality accounting violation |
| `test_integration_flow.py` | 1 | admin records observation → student reads it → prediction reproducible → dashboard summary consistent → preparation/sales/waste → waste analytics → demand forecast → sales history → audit entries → readiness probe |
| `test_regressions.py` | 3 | menu day totals across meal periods; `include_demo=false` filtering on queue endpoints; data-quality report separating sold > prepared from sold + leftover > prepared |

Each test rebuilds the schema and clears model artefacts, so tests are order-independent and never
touch the development database or real artefacts.

### 1a. Logic audit of this pass

A code review after the first delivery found and fixed four defects, each covered by a test above or
by the integration script:

| Defect | Fix |
|---|---|
| `GET /meals` without `meal_period` overwrote an item's several menu rows with whichever row iterated last, and reported one arbitrary period's prepared/sold quantities | menu rows are chosen deterministically (earliest period, available row preferred); an unfiltered menu now reports the day's summed totals |
| Queue analytics ignored the dashboard's demo toggle — `history`, `stats`, `best-times` and `current` always mixed demo rows | every queue read takes `include_demo` and filters `is_demo` |
| The quality report incremented `sold_exceeds_prepared` for two different conditions, double-counting a single record | `sold_exceeds_prepared` and `sold_plus_leftover_exceeds_prepared` are counted and reported separately |
| Date-only columns were defaulted from the UTC date while the dashboard used the local date, so "today" could point at yesterday for a canteen east of UTC | one `local_today()` helper is used for all calendar-date defaults and windows |

## 2. Migration verification

```bash
cd backend
DATABASE_URL="sqlite:///./alembic_check.db" python -m alembic upgrade head
```

**Result:** `Running upgrade -> 0001, initial schema`; 12 tables created
(11 application tables + `alembic_version`). Scratch database removed afterwards.

## 3. Live API + dashboard integration check

```bash
# API
cd backend && python -m uvicorn app.main:app --port 8011
# verification
python scripts/verify_integration.py --base-url http://127.0.0.1:8011
```

**Result: all checks passed.**

* API: `health/ready`, `queue/current`, `dashboard/summary`, `meals`, `queue/history`,
  `waste/analytics`, `analytics/descriptive`, `analytics/inference`, `ml/status`, `ml/evaluation`,
  `analytics/data-quality`, `sales/history`, `audit` — all HTTP 200.
* Dashboard executed through `streamlit.testing.v1.AppTest` with a real admin login:
  login screen rendered → signed in → all eight pages ran without exceptions
  (Dashboard Overview, Queue Management, Meal Management, Demand Forecasting, Food Waste Analytics,
  Machine Learning Analytics, Statistical Reports, Data Management).

Sample summary from that run: queue length 11, crowd `low`, predicted wait 2.6 min,
today's waste 0.87 %, 4 057 demo rows loaded.

## 4. Data-science pipeline scripts

| Command | Result |
|---|---|
| `python scripts/seed_demo.py` | 521 observations, 1 040 service records, 832 sales/preparations/waste rows, 64 menu rows, 8 items, 2 users — all flagged `is_demo=true` |
| `python scripts/train_models.py` | wait model trained on 521 labelled observations; `linear_regression` promoted (MAE 41.71 s vs baseline 67.97 s); demand models fitted per series |
| `python -m data_science.preprocessing.cleaning` | quality report written; 0 duplicates, 0 range violations, 100 % label coverage, 7 wait outliers flagged, 21 service outliers flagged, 0 waste-accounting violations in 832 rows |
| `python -m data_science.eda.eda` | 6 figures + EDA report; mean queue 14.0, mean historical wait 3.9 min (n=1040), r=0.61, 54 stock-out rows |
| `python -m data_science.statistics.report` | descriptive table, correlation matrix, Welch test: n 320/720, diff −1.60 min, 95 % CI [−1.80, −1.41], p≈1.2e−46, Mann-Whitney agrees |
| `python -m data_science.evaluation.report` | `data_science/reports/ml_model_report.md` + `documentation/ml_model_report.md` |
| `python scripts/export_templates.py` | 5 CSV templates + 5 example rows written to `sample_data/templates/` |
| `python scripts/make_notebooks.py` | `01_eda.ipynb`, `02_statistics_and_ml.ipynb` generated and validated with `nbformat.validate` |

Model metrics recorded (demo population):

| Model | n test | MAE | RMSE | R² |
|---|---|---|---|---|
| historical_mean_baseline | 105 | 67.97 s | 84.67 s | −0.186 |
| linear_regression (promoted) | 105 | 41.71 s | 46.68 s | 0.640 |
| decision_tree_cart | 105 | 48.75 s | 60.79 s | 0.389 |

Crowd classification (chronological 80/20, labels derived from measured waits):
kNN 0.81 accuracy / 0.744 F1, decision tree 0.819 / 0.754, logistic regression 0.914 / 0.877.
K-means k=3, silhouette 0.261 (quiet / normal / peak profiles).

## 5. Android application

* Source code, Gradle build files, network-security config and a JVM unit test
  (`ApiContractParsingTest.kt`, Gson parsing of the documented payloads) are included.
* **Not executed:** this host has no JDK, no Android SDK and no Gradle distribution, so the APK could
  not be built and no emulator run was possible. The Kotlin code has therefore not been compiled or
  tested here. Build it in Android Studio following `documentation/installation.md`; the base URL is
  configurable and the API contract it consumes is the same one exercised by the tests above.

## 6. What is *not* covered

| Gap | Reason / mitigation |
|---|---|
| Android build and instrumented UI tests | no JDK/Android SDK on this machine |
| PostgreSQL run | **executed against a real PostgreSQL 16 server** (see §8): `alembic upgrade head` applied `0001` + `0002`, `seed_demo.py` loaded the dataset, API and all dashboard pages ran on it. |
| Real scheduling/retraining job | implemented: `retraining_service` runs an interval job (`RETRAIN_INTERVAL_HOURS`, disable with `RETRAIN_ENABLED=false`), logs every attempt to `model_training_runs`, and exposes `/ml/retrain` + `/ml/training-runs`. A scheduled run was observed firing (§8). |
| Browser-based visual QA of the dashboard | pages were executed headlessly through AppTest; visual polish was not reviewed in a browser |
| Load/performance testing | dataset is small; no throughput claims are made |

## 7. Re-verification — 2026-11-17

The suite and every integration path were executed again in this checkout, independently of the
earlier delivery run, and all results below are from that run.

| Check | Result |
|---|---|
| `python -m pytest tests -q` | 46 passed, 2 warnings, ≈26 s |
| API on `:8011` | `/health` ok, 40 OpenAPI paths, trained wait artefact serving (no fallback) |
| Alembic on a fresh scratch SQLite file | `0001` applied, 12 tables created |
| `seed_demo.py` on that fresh schema | 521 observations / 1 040 service records / 832 sales+prep+waste / 64 menus / 2 users |
| `verify_integration.py` | 13 API checks 200; real admin login; 8/8 dashboard pages without exception |
| `cleaning`, `eda`, `statistics.report`, `evaluation.report` | all exit 0; reports and figures regenerated from stored rows |
| Android DTO ↔ live API contract | every field used by `Dtos.kt` present in the real payloads for login, menu, queue current/stats/history/best-times and readiness |

Environment blockers confirmed again (not new failures): no usable JDK, no Android SDK `platforms/`
or `build-tools/`, no Gradle wrapper JAR (only Gradle 9.6 cached against a project pinned to 8.9),
and no Docker. The Android app therefore remains source-verified and contract-checked but not
compiled; PostgreSQL remains unexercised.

One documentation defect was fixed: `README.md` previously instructed `./gradlew assembleDebug` even
though no wrapper JAR is committed, so that command fails on a fresh clone. It now describes opening
the project in Android Studio for the first sync, consistent with `installation.md`.

## 8. PostgreSQL and the retraining job — 2026-11-17

`docker` is not installed on this host, so `docker compose up --build` could not be executed and the
Dockerfiles remain unbuilt. To test the database layer anyway, a **real PostgreSQL 16 server** was
started locally on a temporary data directory (`pip install pgserver`, a verification-only tool that is
not a project dependency) and the API was pointed at it with the same URL form the compose file uses:
`postgresql+psycopg://postgres:…@127.0.0.1:<port>/canteen_pulse`.

| Step | Result |
|---|---|
| `alembic upgrade head` | `0001` then `0002` applied; `alembic_version = 0002`; 13 tables including `model_training_runs` |
| `python scripts/seed_demo.py` | 521 observations / 1 040 service records / 832 sales+prep+waste / 64 menus / 2 users, all `is_demo=true` |
| `uvicorn app.main:app` on `:8013` | `/health` ok, `/api/v1/health/ready` → `ready` with `database: true`, admin login real |
| `python scripts/verify_integration.py --base-url http://127.0.0.1:8013` | 13 API checks + 8/8 dashboard pages passed on PostgreSQL |
| OpenAPI | 40 paths, including `/api/v1/ml/retrain` and `/api/v1/ml/training-runs` |

### Retraining job

`app/services/retraining_service.py` runs the wait-model retraining on an interval inside the API
process (`RETRAIN_ENABLED`, `RETRAIN_INTERVAL_HOURS`). Each attempt is inserted into
`model_training_runs` *before* training, then updated with the outcome, so failure and
insufficient-data runs stay visible. With `RETRAIN_INTERVAL_HOURS=0.01` to make the interval observable
within one session, both paths ran on PostgreSQL:

| # | Trigger | Status | n | Train/Test | Selected model | Version | Duration |
|---|---|---|---|---|---|---|---|
| 2 | `scheduled` | `trained` | 521 | 416/105 | linear_regression | `20261117T170115Z` | 0.016 s |
| 1 | `manual` | `trained` | 521 | 416/105 | linear_regression | `20261117T170044Z` | 0.023 s |

Four new tests (`tests/test_retraining.py`) cover the recorded manual run, the `insufficient_data`
outcome with an empty database, admin-only access to both endpoints, and the reported schedule when the
scheduler is disabled. All 46 backend tests pass.

---

## 9. Host verification & Android build — 2026-12-03

Executed on Windows 11 with Python 3.13 (`.venv` rebuilt with `--system-site-packages`), Android Studio JBR (OpenJDK 25.0.4), Gradle 9.7.1, Android SDK Platform 35, and Build-Tools 34.0.0:

| Check | Result |
|---|---|
| Backend suite (`cd backend && ..\.venv\Scripts\python.exe -m pytest tests -q`) | **47 passed** in 68.14 s |
| Dashboard + Data Science suites (`.venv\Scripts\python.exe -m pytest admin_dashboard/tests data_science/tests -q`) | **21 passed** (16 dashboard + 5 data science) in 7.48 s |
| Alembic scratch migration (`alembic upgrade head`) | 13 tables (`alembic_version` + 12 ORM tables) |
| Demo seed & training (`seed_demo.py`, `train_models.py`) | 541 observations, 1 080 service records, 832 sales/prep/waste; `linear_regression` promoted (MAE 41.5 s vs baseline 73.6 s, R² 0.6419); 12 demand series trained |
| Data science (`cleaning`, `eda`, `statistics.report`, `evaluation.report`) + `nbformat.validate` | All 4 scripts exited 0; 2/2 notebooks valid |
| Integration (`scripts/verify_integration.py --base-url http://127.0.0.1:8011`) | 13 API checks HTTP 200; 8/8 Streamlit pages passed via `AppTest` |
| Android (`.\gradlew.bat testDebugUnitTest assembleDebug`) | **BUILD SUCCESSFUL** in 2m 14s; `app-debug.apk` (17,577,539 bytes) generated; **8/8 JVM unit tests passed** (`ApiContractParsingTest` 3/3 + `CanteenRepositoryAndViewModelTest` 5/5) |

Not run on this host: Android emulator/device instrumented tests (no `emulator.exe` and `adb devices` empty) and `docker compose up --build` (`docker` not installed).
