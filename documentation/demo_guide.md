# CanteenPulse — Demonstration guide

A scripted walkthrough that shows the whole platform working end to end. Total time ≈ 15 minutes.

## 0. Preparation (once)

```bash
pip install -r requirements.txt
python scripts/init_db.py
python scripts/seed_demo.py
python scripts/train_models.py
```

Terminal 1 — API:

```bash
cd backend && uvicorn app.main:app --reload --port 8000
```

Terminal 2 — dashboard:

```bash
streamlit run admin_dashboard/app.py
```

Open <http://localhost:8000/docs> and <http://localhost:8501>.

Demo credentials: `admin@campus.edu / Admin@12345`, `student@campus.edu / Student@12345`.

---

## 1. Prove the data is demo data (not fake "live" numbers)

1. Dashboard → **Dashboard Overview**. A warning banner states how many rows are `is_demo=true`.
2. Dashboard → **Data Management → Validation report**: row counts per table, duplicates, range and
   accounting checks.
3. Call `GET /api/v1/queue/current` in Swagger: note `source: "demo"`, `is_stale`, `age_minutes`,
   `stale_after_minutes` and `source_notice`.

**Talking point:** the API never presents manual/demo entries as sensor readings.

## 2. Administrator records real conditions

1. Dashboard → **Queue Management**.
2. Enter: people waiting `18`, counters `3`, staff `4`, service time `46`, complexity `mixed`,
   meal period `lunch`. Optionally enter a *measured* remaining wait (only if it was actually timed).
3. Submit — the page confirms the stored observation id.
4. Click **Estimate wait for these conditions**: the returned estimate shows model name, version,
   confidence band, crowd level and whether it is a baseline fallback.

## 3. Student experience

1. Monitor the change in **Queue Management → Current conditions** and in the student app.
2. Android app (or `GET /api/v1/queue/current`): Home shows estimated wait, crowd badge, freshness
   timestamp and the recommended visiting window.
3. **Queue** tab: less-crowded windows plus the last 7 days' hourly queue chart and historical
   waiting-time mean/median/p90.
4. **Menu** tab: items published by the administrator with price and availability.

## 4. Meal operations → demand → waste

1. Dashboard → **Meal Management**: record preparation (`80`), sales (`62`), leftover (`18`),
   discarded (`6`), donated (`2`) for one item today.
2. Try sales `90` with preparation `80` → the API rejects it with a 400 and a clear message
   (data integrity rule).
3. Dashboard → **Demand Forecasting**: generate tomorrow's lunch forecast. Point out
   `predicted_portions`, `baseline_portions`, `recommended_prepare`, `stockout_days_last_14`,
   and the explicit *advisory only* note.
4. Dashboard → **Food Waste Analytics**: totals prepared/sold/leftover/discarded/donated,
   waste % of prepared, weekly trend, item ranking and recommendations.

**Talking point:** leftover is not waste; waste is discarded food. Potential surplus is derived.

## 5. Models and honest metrics

1. Dashboard → **Machine Learning Analytics**.
2. Show the wait-model comparison table: historical-mean baseline vs linear regression vs CART,
   with the chronological test split and sample counts.
3. Click **Train wait model** and re-read the result. If a model cannot beat the baseline the
   message says so and the fallback stays in service.
4. Show the crowd-classification table, the confusion matrices, the decision-tree rules, and the
   note that labels are derived from measured waits.
5. Show **Prediction history** (stored predictions with model version and fallback flag).

## 6. Statistics report

1. Dashboard → **Statistical Reports**.
2. Select *Waiting time*; show mean/median/mode/SD/quartiles and the 95 % CI.
3. Show the correlation heatmap and its interpretation (r ≈ 0.61 between queue length and measured
   remaining wait in demo data).
4. Show the before/after test: H0/H1, group sizes, mean difference, 95 % CI, t statistic, p-value,
   Mann-Whitney agreement and the limitations list.
5. Download the JSON report.

## 7. Data management round trip

1. Dashboard → **Data Management**: download the `queue_observations` template.
2. Fill two rows (one valid, one invalid) and import with **Validate only** enabled — the response
   reports inserted/rejected counts and the offending line.
3. Import again without dry-run to persist the valid row.
4. Export the dataset as CSV and verify it contains the new row.
5. Use **Delete DEMO DATA** with confirmation to show that only `is_demo=true` rows disappear.

## 8. Verification commands to show

```bash
cd backend && python -m pytest tests -q
python scripts/verify_integration.py --base-url http://127.0.0.1:8000
```

## 9. Limitations to state out loud

* Demo data is synthetic; metrics validate the pipeline, not the canteen.
* Android app is source-complete but was not built on this machine (no JDK/SDK).
* Demand models need ~30 recorded days per item/period; otherwise historical means are used.
* Crowd classifier metrics measure rule reproduction, not human judgement.
* A significant p-value from observational data is an association, not proof of causation.
