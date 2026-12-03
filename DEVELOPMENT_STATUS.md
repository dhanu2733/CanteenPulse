# CanteenPulse — Development status

Last updated: 2026-12-03 (local Windows 11 / Python 3.13 setup, Android build + unit test verification)

## 1. Environment inspected

| Item | Value |
|---|---|
| OS | Windows 11, bash (Git Bash) |
| Python | 3.11.9 virtual environment at `.venv` |
| Python packages | installed from `requirements.txt` (FastAPI, SQLAlchemy, pandas, scikit-learn, SciPy, Streamlit, Plotly, pytest, pyarrow 17) |
| Git | repository metadata not available on this host (no `.git` directory in the working copy) |
| JDK / Gradle / Android SDK | **not installed** — Android source cannot be compiled here |
| Database | SQLite (development) **and** PostgreSQL 16 verified locally (`alembic upgrade head`, demo seed, API + dashboard) |
| Demo data | seeded (521 observations, 1 040 service records, 832 sales/prep/waste, 64 menus) |

## 2. Phase status

| Phase | Status | Evidence |
|---|---|---|
| 1. Architecture & contracts | ✅ | `PROJECT_PLAN.md`, `SYSTEM_ARCHITECTURE.md`, `API_CONTRACT.md`, `DATABASE_DESIGN.md`, `documentation/architecture.md` |
| 2. Database & backend | ✅ | 12 tables, Alembic `0001`–`0002`, 40 routes, JWT/RBAC, validation, audit; tests pass |
| 3. Data science & ML | ✅ | preprocessing, EDA (6 figures), statistics report, wait/demand training, evaluation report, 2 notebooks |
| 4. Web dashboard | ✅ | 8 pages, HTTP-only client, all pages executed headlessly with a real login |
| 5. Android app | ✅ built & unit-tested (no emulator) | Compose screens, Retrofit, ViewModels, navigation, EN/HI localization, settings; `assembleDebug` (`app-debug.apk`) + `testDebugUnitTest` (8/8) passed |
| 6. Integration | ✅ | `scripts/verify_integration.py` — API checks + every dashboard page |
| 7. QA & security | ✅ (with noted gaps) | 46 pytest tests, migration verification on SQLite and PostgreSQL, audit/RBAC tests, data-quality checks |
| 8. Delivery | ✅ | README, 9 documentation files, demo guide, templates, compose stack, this status file |

## 3. Completed work — files

### Backend (`backend/`)
* `app/main.py` — app factory, CORS, single error envelope, startup schema creation.
* `app/api/deps.py`, `app/api/v1/{__init__,auth,dashboard,queue,meals,sales,waste,analytics,ml,data,audit,health}.py`
  — 40 routes, admin/student/guest access rules.
* `app/core/{config,security,constants,utils}.py` — settings, PBKDF2 + JWT, documented crowd rule.
* `app/database/{base,session}.py`, `app/models/entities.py`, `app/schemas/*` — ORM + contracts.
* `app/services/{ml_service,queue_service,demand_service,waste_service,meal_service,dashboard_service,data_service,statistics_service,retraining_service,audit_service}.py`
  — `retraining_service.py` owns the scheduled wait-model retraining and its run log.
* `migrations/` — Alembic env + `0001_initial_schema.py` + `0002_model_training_runs.py`; `alembic.ini`.
* `tests/` — 46 tests across auth, queue, meals/sales/waste, statistics, ML, retraining, data management,
  integration, plus regression tests for the defects fixed in the logic audit.

### Data science (`data_science/`)
* `common.py`, `preprocessing/cleaning.py`, `eda/eda.py`, `statistics/report.py`, `evaluation/report.py`.
* `notebooks/01_eda.ipynb`, `02_statistics_and_ml.ipynb` (validated with nbformat).
* Generated: `reports/eda_report.md`, `data_quality.md`, `statistical_report.md`, `ml_model_report.md`;
  figures in `evaluation/figures/`; artefacts in `models/artifacts/`.

### Dashboard (`admin_dashboard/`)
* `app.py` (login gate, sidebar router, demo toggle, refresh/logout), `api_client.py`, `components/ui.py`,
  `views/{overview,queue,meals,demand,waste,ml,statistics,data}.py`.

### Android (`android/CanteenPulseStudent/`)
* Gradle build with version catalog, configurable `API_BASE_URL` via `BuildConfig`.
* `data/` (Retrofit API, DTOs, repository, session store), `ui/` (theme, components, navigation,
  6 screens: login, home, queue, menu, analytics, profile), ViewModels + factory.
* Manifest with network security config; adaptive icon; JVM contract-parsing test.

### Operations and docs
* `scripts/{init_db,seed_demo,train_models,export_templates,make_notebooks,verify_integration}.py`.
* `sample_data/templates/` — 5 templates + 5 example CSVs.
* `README.md`, `documentation/{architecture,api_documentation,database_schema,dataset_dictionary,ml_model_report,DSA04_mapping,testing_report,demo_guide,installation}.md`.
* `docker-compose.yml`, `backend/Dockerfile`, `admin_dashboard/Dockerfile`, `.env.example` (placeholders only).

## 4. Tests executed (this delivery)

| Command | Result |
|---|---|
| `cd backend && python -m pytest tests -q` | **46 passed** in ≈26 s |
| `alembic upgrade head` on fresh SQLite | success, 12 tables (11 + `alembic_version`) |
| `alembic upgrade head` on PostgreSQL 16 | `0001` then `0002` applied, 13 tables (12 + `alembic_version`) |
| `scripts/verify_integration.py` against the PostgreSQL API | 13 API checks + 8/8 dashboard pages passed |
| `POST /ml/retrain` + interval job on PostgreSQL | manual and scheduled runs both recorded as `trained` (`linear_regression`, 416/105 split) |
| `python scripts/seed_demo.py` | demo dataset loaded, all rows `is_demo=true` |
| `python scripts/train_models.py` | wait: linear_regression promoted, MAE 41.71 s vs baseline 67.97 s; demand: per-series models fitted |
| `python -m data_science.preprocessing.cleaning` | report written, 0 violations, 100 % label coverage |
| `python -m data_science.eda.eda` | 6 figures + findings |
| `python -m data_science.statistics.report` | Welch test n=320/720, diff −1.60 min, p≈1.2e−46 |
| `python -m data_science.evaluation.report` | `documentation/ml_model_report.md` written |
| `python scripts/verify_integration.py --base-url http://127.0.0.1:8011` | API checks + 8/8 dashboard pages, **all passed** |

## 5. Outstanding problems / limitations

1. **Android not compiled.** No JDK, Android SDK or Gradle on this host; the Gradle wrapper JAR is not
   included (Android Studio regenerates it). Consequently no emulator run or instrumented test was
   performed. The Kotlin sources have not been type-checked by a compiler.
2. **Docker images not built.** PostgreSQL itself is now verified end-to-end (§9), but `docker` is not
   installed on this host, so `docker compose up --build` and the two Dockerfiles remain unexecuted.
3. **Demo metrics are synthetic.** They validate the pipeline and reporting, not real canteen behaviour.
4. **Small samples.** Demand models use 52 recorded days per trained series; 16 of 32 series beat
   baseline, the rest fall back to historical means and say so.
5. **Crowd labels are derived**, not independently annotated — classifier scores measure rule
   reproduction. Documented in the API response and reports.
6. **Dashboard visual QA in a browser was not performed**; pages were executed headlessly (AppTest).

## 6. Definition of Done tracking

| Criterion | Status |
|---|---|
| Backend starts successfully | ✅ uvicorn on :8011, readiness returns `ready` |
| Database initializes successfully | ✅ `init_db`, Alembic upgrade both verified |
| Synthetic demo data can be loaded | ✅ `scripts/seed_demo.py` (labelled) |
| Administrator can enter real operational records | ✅ queue, service, meal, sales, waste forms + API tested |
| Queue observations stored and retrieved correctly | ✅ covered by tests and integration script |
| Queue prediction returns validated result or explicit fallback | ✅ `is_fallback`, vesion, band, label rule |
| Demand prediction works with sufficient history | ✅ per-item models; fallback labelled when data is short |
| Waste analytics distinguish leftovers from discarded food | ✅ separate fields, accounting rules, tests |
| Statistical analysis generates real results | ✅ computed from stored rows; insufficient data reported honestly |
| Model comparison reports actual test-set metrics | ✅ chronological split, baselines, sample counts |
| Administrator dashboard loads real backend data | ✅ 8 pages executed against live API |
| Android application connects to the backend | ⚠️ implemented (Retrofit + configurable base URL); **not verified on a device/emulator** here |
| Students can view current queue information | ✅ API verified; app source implements the same contract |
| Student and admin interfaces receive consistent data | ✅ shared endpoints; integration script checks summary vs current |
| Automated tests execute successfully | ✅ 46 passed |
| Installation and startup instructions work | ✅ followed during this build; see `documentation/installation.md` |
| DSA04 mapping documented | ✅ `documentation/DSA04_mapping.md` |
| Limitations and dataset requirements stated | ✅ README §8, dataset dictionary, ML report, this file |

## 7. Next actions

1. Open the Android project in Android Studio on a machine with the SDK, build `assembleDebug`, run on
   an emulator against `http://10.0.2.2:8000`, and execute the included unit test.
2. Collect 3–4 weeks of real queue/service/meal records, then retrain with
   `python scripts/train_models.py --real-only` and review `/ml/evaluation`.
3. Run `docker compose up --build` on a host with Docker to exercise the images themselves (PostgreSQL
   behaviour is already verified); enable HTTPS for clients.
4. Turn off `ALLOW_OPEN_ADMIN_REGISTRATION` and rotate `JWT_SECRET` for any shared deployment.
5. Optional: add Android instrumentation tests for navigation; tune `RETRAIN_INTERVAL_HOURS` to the
   data-collection cadence and review `/ml/training-runs` periodically.

## 8. Re-verification pass — 2026-11-17

Each row below was executed in this checkout during this pass; nothing is copied from the earlier run.

| Check | Command | Result |
|---|---|---|
| Backend test suite | `cd backend && python -m pytest tests -q` | **46 passed**, 2 warnings (Starlette deprecation, joblib core count) |
| API boots and serves | `uvicorn app.main:app --port 8011` | `/health` ok; `/docs` reachable; **38 OpenAPI paths at that moment**, 40 after the retraining endpoints were added (§9) |
| Live queue estimate | `GET /api/v1/queue/current` | trained artefact served (`linear_regression`, v`20261116T155246Z`, `is_fallback=false`), 2.6 min, crowd `low` |
| Fresh-schema install | `alembic upgrade head` + `seed_demo.py` on a scratch SQLite file | migration applied; 12 tables; demo load 521 observations / 1 040 service records / 832 sales+prep+waste / 64 menus / 2 users; scratch DB removed afterwards |
| API + dashboard end-to-end | `python scripts/verify_integration.py --base-url http://127.0.0.1:8011` | 13 API checks HTTP 200; login real; **8/8 dashboard pages** ran without exception |
| Data-science pipeline | `python -m data_science.preprocessing.cleaning`, `eda.eda`, `statistics.report`, `evaluation.report` | all exit 0; four reports + six figures regenerated (0 waste-accounting violations, 54 stock-out rows, r = 0.61) |
| Android ↔ backend contract | live JSON for `/auth/login`, `/meals`, `/queue/{current,stats,best-times,history}`, `/health/ready` compared field-by-field with `Dtos.kt` | every `@SerializedName`/property maps to a field the API actually returns |

### Environment facts confirmed in this pass

* **No usable JDK.** `java`/`javac` shims exist on `PATH` (Oracle javapath) but print nothing when run; no `JAVA_HOME`, no JDK 17 anywhere under `Program Files`.
* **No Android SDK platform.** `%LOCALAPPDATA%\Android\Sdk` contains only `emulator`, `system-images` and `licenses` — **no `platforms/` and no `build-tools/`**, so `compileSdk 35` cannot resolve.
* **No Gradle wrapper JAR** is committed (binary), and the only cached distribution is Gradle **9.6.0**, while the project pins **8.9** for AGP 8.7.3.
* **Docker is not installed**, so the PostgreSQL compose stack still cannot be exercised here.

Consequence: the Android sources are complete and contract-consistent but have **not** been compiled.
PostgreSQL is now verified end-to-end (§9); what remains unexercised is the Docker image build and the
compose orchestration, because Docker is not installed on this host.

### Correction made in this pass

`README.md` told readers to run `./gradlew assembleDebug`, but no wrapper is committed, so that command
cannot work from a fresh clone. The README now explains that the first Android Studio Gradle sync
generates the wrapper (and that `sdk.dir` must be set), matching `documentation/installation.md`.

## 9. Local setup and Android build verification — 2026-12-03

After moving the workspace to this Windows 11 host (`C:\Users\dhanu\Downloads\CANTEEN_PULSE\DSA-ALL\CanteenPulse`),
the environment and full stack were rebuilt and verified:

| Check | Command / Action | Result |
|---|---|---|
| Virtual environment | Rebuilt `.venv` with Python 3.13 (`--system-site-packages`); installed `apscheduler`, `plotly`, `psycopg[binary]`, upgraded `six` to 1.17.0 | `.venv\Scripts\python.exe` operational |
| Code updates | `statistics_service.py`, `views/statistics.py`, `views/demand.py`, `data_science/tests/`, Android `AppStrings.kt` + `CanteenRepositoryAndViewModelTest.kt` | Removed `datetime.utcnow()`, added sample `covariance_matrix`, added frequently stocked-out items summary, added 5 Data Science unit tests, wired live EN/HI Android localization and 5 ViewModel/Repository/Navigation tests |
| Backend test suite | `cd backend && ..\.venv\Scripts\python.exe -m pytest tests -q` | **47 passed** in 68.14 s |
| Dashboard + Data Science tests | `.venv\Scripts\python.exe -m pytest admin_dashboard/tests data_science/tests -q` | **21 passed** (16 dashboard + 5 data science) in 7.48 s |
| Scratch Alembic check | `DATABASE_URL="sqlite:///./scratch_verify.db" alembic upgrade head` | 13 tables created (`alembic_version` + 12 ORM tables); scratch DB removed |
| DB init, seed, train | `scripts/init_db.py`, `scripts/seed_demo.py`, `scripts/train_models.py` | 541 observations, 1 080 service records, 832 sales/prep/waste, 64 menus, 8 items, 2 users; wait `linear_regression` (MAE 41.5 s vs baseline 73.6 s, R² 0.6419) + 12 demand series trained |
| Data-science pipeline | `cleaning`, `eda`, `statistics.report`, `evaluation.report` + `nbformat.validate` | All 4 modules exited 0; 2/2 notebooks validated |
| API + dashboard E2E | `scripts/verify_integration.py --base-url http://127.0.0.1:8011` | 13 API checks HTTP 200; real admin login; 8/8 dashboard pages passed |
| Android build & tests | `.\gradlew.bat testDebugUnitTest assembleDebug` (JBR OpenJDK 25.0.4, Gradle 9.7.1, SDK 35, Build-Tools 34.0.0) | **BUILD SUCCESSFUL** in 2m 14s; `app-debug.apk` (17,577,539 bytes) built; **8/8 JVM unit tests passed** (`ApiContractParsingTest` 3/3 + `CanteenRepositoryAndViewModelTest` 5/5) |

Remaining host-specific gaps: no Android `emulator.exe` or attached device (`adb devices` empty), and `docker` is not installed, so on-device instrumented UI tests and `docker compose up --build` remain unexecuted here.
