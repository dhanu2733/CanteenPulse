# CanteenPulse — Real-data ingestion walkthrough

This guide takes you from an empty database to a first trustworthy model using **real**
canteen records collected over one week (three to four weeks is better). It assumes you
have already run `python scripts/init_db.py` and can reach the API and dashboard.

Goal: replace `is_demo=true` rows with real rows, then retrain with
`python scripts/train_models.py --real-only`.

---

## 0. Before you start (one-time setup)

1. Create the real canteen and items. Log in as admin, then in **Meal Management** create
   each food item (name, category, price, availability). Note the `food_item_id` for each —
   you will need it in the CSVs.
2. Decide the canteen id (default `1`) and the meal periods you actually serve
   (`breakfast`, `lunch`, `snack`, `dinner`).
3. Download all five templates: **Data Management → Templates** or
   `GET /api/v1/data/templates/{kind}`. Save them in one folder.
4. Print or open the templates on a tablet so staff can fill them during service.

---

## 1. What to record, and when

| Dataset | When | Who | Minimum per day |
|---|---|---|---|
| `queue_observations` | Every 15–30 min during service | Counter staff | 8–12 snapshots |
| `service_records` | Per customer served (or sampled 1-in-3) | Counter staff | 20–40 timings |
| `food_preparation` | Once per item per meal period, before service | Kitchen | 1 row per (item, period) |
| `meal_sales` | End of each meal period (or running tally) | Counter | 1 row per (item, period) |
| `food_waste` | End of each meal period | Kitchen | 1 row per (item, period) |

**Do not** record a `remaining_wait_minutes` unless someone actually timed the tail of the
queue. Guessing it poisons the training label. Leave it blank — the row still feeds
queue-length statistics.

---

## 2. Field-by-field rules

### `queue_observations` (one row per snapshot)

- `observed_at`: local service time converted to UTC ISO-8601 (`2026-11-17T12:30:00Z`).
  Use the same clock for every row; do not back-date.
- `queue_length`: people visibly waiting (not seated). Count, do not estimate from memory.
- `active_counters`, `available_staff`: integers actually on the floor at that moment.
- `recent_avg_service_time_sec`: average of the last 5–10 served customers' service times.
- `order_complexity`: `simple` / `mixed` / `complex` (majority of orders in the queue).
- `meal_period`: which menu is currently being served.
- `remaining_wait_minutes`: measured tail wait only; otherwise blank.
- `source`: keep `manual` for hand-entered rows.
- `notes`: free text (e.g. "exam week", "rain"). Useful for later outlier review.

### `service_records` (one row per served customer)

- `arrived_at` ≤ `service_start_at` ≤ `service_completed_at`.
- `operational_phase`: `before` for the baseline week, `after` once you change anything
  (extra counter, new menu). This drives the before/after inference report.
- `order_size`: `small` / `medium` / `large`.
- `counter_id`: which counter served them (for per-counter analysis later).

### `food_preparation`, `meal_sales`, `food_waste` (one row per item per period)

- `date`: calendar date (`YYYY-MM-DD`) of the meal period.
- `quantity_prepared` ≥ `quantity_sold` (enforced by the API).
- Waste rule: `discarded + donated ≤ leftover` (enforced, 422 otherwise).
- `unit_price` in `meal_sales`: selling price that day (for revenue analytics).

---

## 3. Daily routine (≈ 10 minutes)

1. **Before service**: enter preparation rows (or keep them in the CSV and import at day end).
2. **During service**: take queue snapshots every 15–30 min on the tablet.
3. **After service**: tally sales and waste, append to the CSVs.
4. **End of day**: import with `dry_run=true` first, fix any reported line, then import for real.

---

## 4. Import procedure

```bash
# 1. Validate only — writes nothing
curl -s -X POST "http://localhost:8000/api/v1/data/import?kind=queue_observations&dry_run=true" \
  -H "Authorization: Bearer $TOKEN" -F "file=@queue_observations.csv"

# 2. Real import (mark rows as real data, not demo)
curl -s -X POST "http://localhost:8000/api/v1/data/import?kind=queue_observations&is_demo=false" \
  -H "Authorization: Bearer $TOKEN" -F "file=@queue_observations.csv"
```

Repeat for `service_records`, `food_preparation`, `meal_sales`, `food_waste`. Imports are
upserted on the natural key, so re-importing a corrected file does not duplicate rows.

After importing, run **Data Management → Validation report** and confirm:
- 0 duplicate timestamps,
- 0 range violations,
- 0 waste-accounting violations,
- leftover and discarded both reported separately.

---

## 5. Verify the data is real

```bash
# Row counts and demo flags
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/analytics/data-quality
# Confirm demo rows are gone (or only yours remain)
curl -s -H "Authorization: Bearer $TOKEN" "http://localhost:8000/api/v1/queue/current?include_demo=false"
```

Once real rows exist, you can delete the demo data:

```bash
curl -s -X DELETE -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/data/demo
```

This removes only `is_demo=true` rows and never touches real records.

---

## 6. Retrain and review

```bash
python scripts/train_models.py --real-only
python -m data_science.evaluation.report
```

Then open **Machine Learning Analytics** and check:
- `n_training_samples` reflects your real rows,
- the promoted model still beats the historical-mean baseline on the chronological test split,
- if it does not, the fallback stays in service and the message says so — collect more weeks.

Also run the before/after inference report once you have an `after` phase:

```bash
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/analytics/inference
```

---

## 7. Common pitfalls

- **Mixing demo and real rows in reports.** Always pass `include_demo=false` once real data exists,
  or the demo rows will dominate the statistics.
- **Back-dating observations.** The chronological train/test split assumes time order; editing
  `observed_at` after the fact breaks it.
- **Recording measured waits that were never measured.** Leave `remaining_wait_minutes` blank.
- **One giant import at the end of the month.** Daily imports keep `is_stale` and freshness
  meaningful and let you catch data-entry errors early.
- **Forgetting `operational_phase`.** Without `before`/`after` labels the inference report
  returns `insufficient_data`.

---

## 8. How much data is "enough"

| Artefact | Minimum | Comfortable |
|---|---|---|
| Queue wait model | 30 labelled observations | 200+ over 3–4 weeks |
| Crowd classifier | 30 labelled observations | 200+ |
| K-means profiles | 20 operating-hour profiles | 4 weeks of snapshots |
| Demand models | 30 days per (item, meal period) | 8+ weeks |
| Before/after test | 2 records per group | 30+ per group |

Until then the API returns explicit fallbacks (`is_fallback=true`) and the dashboard says so.
