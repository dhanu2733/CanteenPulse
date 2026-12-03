# CanteenPulse — Dataset dictionary

Two populations exist and are never mixed silently:

| Population | Marker | Created by |
|---|---|---|
| **Real operational data** | `is_demo = false` | admin dashboard forms, API calls, CSV imports |
| **Synthetic demo data** | `is_demo = true`, queue `source = "demo"`, notes prefixed `DEMO DATA` | `python scripts/seed_demo.py` |

Analytics endpoints take `include_demo` (default true in development) and echo the population used.
`DELETE /api/v1/data/demo` deletes only `is_demo=true` rows.

## 1. `queue_observations` — queue conditions

| Field | Type | Meaning |
|---|---|---|
| `id` | int | observation id |
| `canteen_id` | int | canteen reference |
| `observed_at` | timestamp (UTC) | when the conditions were observed |
| `queue_length` | int | people waiting ahead of a newly arriving student |
| `active_counters` | int | counters currently serving |
| `available_staff` | int | staff present in the canteen |
| `recent_avg_service_time_sec` | float | recent average time to serve one order |
| `order_complexity` | text | `simple` \| `mixed` \| `complex` |
| `meal_period` | text | `breakfast` \| `lunch` \| `snack` \| `dinner` |
| `remaining_wait_seconds` | int? | **measured forward wait for this snapshot** (label) |
| `source` | text | `manual` \| `sensor` \| `import` \| `demo` |
| `notes` | text? | free text |
| `is_demo` | bool | synthetic row |
| `created_by` | int? | administering user |

> `remaining_wait_seconds` is the only target of the wait model. It is captured by timing the tail of
> the queue at that moment; it is **not** another customer's arrival-to-service time.

## 2. `service_records` — historical customer timings

| Field | Meaning |
|---|---|
| `arrived_at` | customer joined the queue |
| `service_start_at` | customer reached the counter |
| `service_completed_at` | order handed over |
| `order_size` | items in the order |
| `meal_period`, `counter_id` | context |
| `operational_phase` | `before` / `after` an operational change (used by the hypothesis test) |

Derived: `wait = service_start_at − arrived_at` (**historical total wait**),
`service = service_completed_at − service_start_at`.

## 3. `food_preparation`

`canteen_id`, `food_item_id`, `date`, `meal_period`, `quantity_prepared` — portions cooked for that
item/period/day.

## 4. `meal_sales`

`quantity_sold` (what was rung up), `unit_price` (optional snapshot of the price at sale time).
Sales understate demand when an item sells out — the API reports `stockout` flags and
`stockout_days_last_14` for this reason.

## 5. `food_waste`

| Field | Meaning |
|---|---|
| `quantity_leftover` | portions remaining after service (**not waste by itself**) |
| `quantity_discarded` | portions thrown away (**this is waste**) |
| `quantity_donated` | portions given away instead of binned |

Derived metrics:

* `waste_pct_of_prepared = quantity_discarded / quantity_prepared × 100`
* `surplus_pct_of_prepared = quantity_leftover / quantity_prepared × 100`
* `potential_surplus = leftover − discarded − donated`
* `sell_through_pct = quantity_sold / quantity_prepared × 100`

## 6. `menus`, `food_items`

`food_items`: name, category, price, vegetarian flag, active flag.
`menus`: per date + meal period, availability and optional price override, so a menu can change
without touching the item master.

## 7. CSV collection templates

Header-only templates and one example row each live in `sample_data/templates/`
(regenerate with `python scripts/export_templates.py`).

### `queue_observations_template.csv`
```
canteen_id,observed_at,queue_length,active_counters,available_staff,recent_avg_service_time_sec,order_complexity,meal_period,remaining_wait_minutes,source,notes
```

### `service_records_template.csv`
```
canteen_id,arrived_at,service_start_at,service_completed_at,order_size,meal_period,counter_id,operational_phase
```

### `food_preparation_template.csv`
```
canteen_id,food_item_id,date,meal_period,quantity_prepared
```

### `meal_sales_template.csv`
```
canteen_id,food_item_id,date,meal_period,quantity_sold,unit_price
```

### `food_waste_template.csv`
```
canteen_id,food_item_id,date,meal_period,quantity_leftover,quantity_discarded,quantity_donated
```

Rules for imports:

* UTF-8, comma separated, header required; maximum 5 MB.
* `date` = `YYYY-MM-DD`; timestamps = ISO-8601 with timezone (`…Z`).
* Re-importing a row with the same natural key updates it instead of duplicating.
* Invalid rows are skipped and reported with their line number; the response states how many were
  inserted, updated and rejected.

## 8. Data collection plan

| Dataset | Frequency | Minimum for modelling |
|---|---|---|
| Queue observations | every 30 min during each meal window | 30 labelled observations for the wait model |
| Service records | 10–20 customers per meal period | 2+ per group for a hypothesis test (30+ recommended) |
| Sales/preparation/waste | once per item per meal period | 30 recorded days per item/period for a trained demand model |

Collect real data for 3–4 weeks before trusting trained models; until then the documented
fallbacks are used and clearly flagged.
