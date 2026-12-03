# CanteenPulse — Installation

## Prerequisites

| Component | Requirement |
|---|---|
| Backend / data science / dashboard | Python 3.11+ (3.11.9 used during development) |
| Database | SQLite (bundled) for development; PostgreSQL 16 optional for deployment |
| Dashboard | Any modern browser |
| Android app | Android Studio (Ladybug or newer), JDK 17, Android SDK 35, Gradle 8.9 |

Python dependencies are pinned in `requirements.txt`.

---

## 1. Python environment

```bash
git clone <repository-url> CanteenPulse
cd CanteenPulse

python -m venv .venv
source .venv/bin/activate         # Windows (Git Bash): source .venv/Scripts/activate
                                  # Windows (PowerShell): .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Verify:

```bash
python -c "import fastapi, sqlalchemy, pandas, sklearn, scipy, streamlit, plotly; print('ok')"
```

## 2. Configuration

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Paste the generated value into `.env` as `JWT_SECRET`. Never commit `.env`.
Defaults assume SQLite at the repository root and a local API on port 8000.

## 3. Database

```bash
python scripts/init_db.py        # creates tables + default canteen
# or, for a managed schema:
cd backend && alembic upgrade head && cd ..
```

Load labelled demo data (optional but recommended for a first run):

```bash
python scripts/seed_demo.py
python scripts/seed_demo.py --days 30      # shorter history
python scripts/seed_demo.py --clear        # remove demo rows only
```

Create your first real accounts:

```bash
cd backend
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@yourcampus.edu","password":"ChangeMe123!","full_name":"Canteen Admin","role":"admin"}'
```

(With `ALLOW_OPEN_ADMIN_REGISTRATION=false`, create the first admin with the flag on, then turn it off.)

## 4. Run the API

```bash
cd backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

* Swagger UI: <http://localhost:8000/docs>
* Readiness: <http://localhost:8000/api/v1/health/ready>
* Use `--host 0.0.0.0` so a phone on the same network can reach the API.

## 5. Run the dashboard

```bash
# from the repository root, with the venv active
streamlit run admin_dashboard/app.py
```

Open <http://localhost:8501> and sign in with an administrator account. If the API runs elsewhere,
set `API_BASE_URL` before starting:

```bash
API_BASE_URL=http://192.168.1.20:8000 streamlit run admin_dashboard/app.py
```

## 6. Train models

```bash
python scripts/train_models.py               # wait + demand
python scripts/train_models.py --real-only   # exclude demo rows
python -m data_science.evaluation.report     # regenerate the model report
```

Artefacts go to `data_science/models/artifacts/`. Without artefacts the API serves the documented
fallbacks and says so.

### Scheduled retraining

The API retrains the wait model on an interval and records every attempt:

```bash
RETRAIN_ENABLED=true          # default; false switches the job off entirely
RETRAIN_INTERVAL_HOURS=24     # default interval
```

The job lives inside the API process, so it only runs while uvicorn is up. Each attempt — `trained`,
`baseline_kept`, `insufficient_data` or `failed` — is written to `model_training_runs` and listed under
**Machine Learning Analytics → Scheduled retraining**, which also has a "Run retraining now" button
(`POST /api/v1/ml/retrain`). History and the next scheduled run come from
`GET /api/v1/ml/training-runs`; `/ml/status` exposes the same schedule block.

## 7. Android app

```bash
cd android/CanteenPulseStudent
```

1. Create `local.properties` (git-ignored) with your SDK path and API address:

```properties
sdk.dir=C\:\\Users\\<you>\\AppData\\Local\\Android\\Sdk
canteenpulse.apiBaseUrl=http://10.0.2.2:8000
```

2. Open the folder in Android Studio and let Gradle sync (it will fetch Gradle 8.9 and create the
   wrapper JAR if your checkout does not include one).
3. Run on an emulator, or build from the command line:

```bash
./gradlew assembleDebug            # Windows: gradlew.bat assembleDebug
```

**Base URL options**

| Target | URL |
|---|---|
| Emulator → backend on the same computer | `http://10.0.2.2:8000` |
| Physical device on the same Wi-Fi | `http://<computer-LAN-IP>:8000` (start uvicorn with `--host 0.0.0.0`) |
| Production | HTTPS host in the Gradle property |

The address can also be changed inside the app (**Profile → Backend connection**) and tested with
**Test connection**. Cleartext HTTP is allowed only for `10.0.2.2`, `127.0.0.1` and `localhost`;
everything else requires HTTPS (`res/xml/network_security_config.xml`).

## 8. Tests

```bash
cd backend && python -m pytest tests -q
cd .. && python scripts/verify_integration.py --base-url http://127.0.0.1:8000
```

## 9. Docker (PostgreSQL + API + dashboard)

```bash
cp .env.example .env
# edit .env: set JWT_SECRET and a strong POSTGRES_PASSWORD
docker compose up --build
```

* API: <http://localhost:8000/docs>
* Dashboard: <http://localhost:8501>
* Models are stored in the `canteen_models` volume; the database in `canteen_db`.
* The images and this orchestration have **not** been executed where the project was verified (Docker is
  not installed there). The database layer itself was checked against a real PostgreSQL 16 server:
  migrations `0001` + `0002`, `seed_demo.py`, the API and all eight dashboard pages.
* Open admin registration is disabled in the compose environment; create the first administrator
  with a temporary flag change or by direct DB insert, then keep it off.

To seed demo data against the containerised API:

```bash
docker compose exec api python /app/../scripts/seed_demo.py   # if scripts are mounted
# or, from the host with DATABASE_URL pointing at the container:
DATABASE_URL="postgresql+psycopg://canteen_user:change_me@localhost:5432/canteen_pulse" python scripts/seed_demo.py
```

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| Dashboard shows "Cannot reach the CanteenPulse API" | Start uvicorn; verify `API_BASE_URL`; check the port |
| 401 after some time | token expired (default 120 min) — sign in again |
| Retraining never runs | it runs inside the API process: check `RETRAIN_ENABLED`, `RETRAIN_INTERVAL_HOURS`, and that uvicorn was not restarted before the interval elapsed |
| `Model fallback` in predictions | not enough labelled observations or no artefact — run `scripts/train_models.py` |
| Android cannot connect | backend started with `--host 0.0.0.0`; correct LAN IP; firewall open on port 8000 |
| `sold + leftover exceeds prepared` on waste entry | correct the preparation or sales record first |
| Windows `pyarrow requires NumPy 2` | `pip install -r requirements.txt` (pins a compatible pyarrow) |
