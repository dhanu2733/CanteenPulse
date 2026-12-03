# CanteenPulse — Database schema

Default development engine: **SQLite** (`sqlite:///./canteen_pulse.db`).
Production: **PostgreSQL 16** via `DATABASE_URL` (`postgresql+psycopg://…`).
All models are dialect-neutral SQLAlchemy 2.0 typed declarative; timestamps use
`DateTime(timezone=True)` and are stored in UTC.

## 1. ER diagram

```
users ──────┐                                  canteens ───────────────────────────────┐
  │ 1       │ created_by                          │ 1                                  │
  │         ▼                                     ├──< food_items                       │
  │   queue_observations ────────────────────────┤        │ 1                          │
  │   audit_logs                                  │        ├──< menus                   │
  │                                               │        ├──< food_preparation        │
  └──< prediction_history ───────────────────────┤        ├──< meal_sales               │
                                                  │        └──< food_waste               │
                                                  ├──< service_records                  │
                                                  └──< prediction_history                 │
```

## 2. Tables

### `users`
| Column | Type | Constraints |
|---|---|---|
| id | int | PK |
| email | varchar(255) | unique, not null, indexed |
| hashed_password | varchar(255) | not null (`pbkdf2_sha256$iterations$salt$hash`) |
| full_name | varchar(120) | not null |
| role | varchar(20) | not null, default `student` (`admin`/`student` enforced in schema layer) |
| is_active | bool | default true |
| created_at | timestamptz | not null |

### `canteens`
`id` PK · `name` unique · `location` · `opening_time` (HH:MM) · `closing_time` · `is_active` · `created_at`.

### `food_items`
`id` PK · `canteen_id` FK→canteens (CASCADE) · `name` · `category`
(breakfast/main/snack/beverage/dessert) · `price` Numeric(10,2) · `is_vegetarian` · `is_active` · `created_at`.
Unique (`canteen_id`, `name`); index (`canteen_id`, `is_active`).

### `menus`
`id` PK · `canteen_id` FK · `food_item_id` FK · `date` · `meal_period`
(breakfast/lunch/snack/dinner) · `is_available` · `price_override` Numeric(10,2) null · `created_at`.
Unique (`food_item_id`, `date`, `meal_period`); index (`date`, `meal_period`).

### `queue_observations` — training source for **remaining** wait
| Column | Type | Notes |
|---|---|---|
| id | int | PK |
| canteen_id | FK→canteens | with `observed_at` indexed |
| observed_at | timestamptz | must not be > 5 min in the future |
| queue_length | int | people ahead of a new arrival, 0–500 |
| active_counters | int | 1–20 |
| available_staff | int | 0–50 |
| recent_avg_service_time_sec | float | > 0, ≤ 900 |
| order_complexity | varchar(10) | simple / mixed / complex |
| meal_period | varchar(12) | breakfast / lunch / snack / dinner |
| remaining_wait_seconds | int null | **regression label** — measured forward wait |
| source | varchar(12) | manual / sensor / import / demo |
| notes | varchar(255) | |
| is_demo | bool | default false, indexed |
| created_by | FK→users null | |
| created_at | timestamptz | |

Indexes: (`canteen_id`, `observed_at`), (`is_demo`).

### `service_records` — historical **total** wait
`id` · `canteen_id` FK · `arrived_at` · `service_start_at` · `service_completed_at` ·
`order_size` · `meal_period` · `counter_id` varchar(20) · `operational_phase`
(`before`/`after`/NULL, used by the hypothesis test) · `is_demo` · `created_at`.
Indexes: (`canteen_id`, `arrived_at`), (`operational_phase`).

Derived, never stored twice: `wait = service_start_at − arrived_at`,
`service = service_completed_at − service_start_at`.

### `food_preparation`
`id` · `canteen_id` · `food_item_id` · `date` · `meal_period` · `quantity_prepared` int ≥ 0 ·
`is_demo` · `created_at`. Unique (`food_item_id`, `date`, `meal_period`).

### `meal_sales`
`id` · `canteen_id` · `food_item_id` · `date` · `meal_period` · `quantity_sold` int ≥ 0 ·
`unit_price` Numeric(10,2) null · `is_demo` · `created_at`. Unique (`food_item_id`, `date`, `meal_period`).

### `food_waste`
`id` · `canteen_id` · `food_item_id` · `date` · `meal_period` · `quantity_leftover` ·
`quantity_discarded` · `quantity_donated` · `is_demo` · `created_at`.
Unique (`food_item_id`, `date`, `meal_period`); index (`date`).
Rule: `discarded + donated ≤ leftover`.

### `prediction_history`
`id` · `canteen_id` null · `prediction_type` (queue_wait/demand/crowd) · `model_name` ·
`model_version` · `input_payload` text · `output_payload` text · `is_fallback` · `user_id` null ·
`created_at` (indexed with `prediction_type`).

### `model_training_runs` — retraining log
`id` · `model` varchar(40) (currently `wait`) · `trigger_type` (`scheduled`/`manual`) ·
`status` (`running`/`trained`/`baseline_kept`/`insufficient_data`/`failed`) · `include_demo` ·
`started_at` · `finished_at` null · `duration_seconds` float null · `n_samples` · `n_train` ·
`n_test` · `selected_model` · `model_version` · `beat_baseline` bool null · `message` text ·
`error` text · `metrics` text (JSON: per-model test metrics, baseline name, split) · `created_by` FK→users
null · `created_at`. Index on `started_at`.

The row is written *before* training starts, so a crashed or failed run is still visible; nothing is
recorded as `trained` unless an artefact was actually saved.

### `audit_logs`
`id` · `user_id` null · `user_email` snapshot · `action` · `entity` · `entity_id` · `details` ·
`ip_address` · `created_at` (indexed).

## 3. Integrity rules enforced by the service layer

1. `meal_sales.quantity_sold ≤ food_preparation.quantity_prepared` (400 otherwise).
2. `food_waste`: `discarded + donated ≤ leftover`; `sold + leftover ≤ prepared`.
3. Wait labels: only `queue_observations.remaining_wait_seconds` trains the remaining-wait model.
4. `observed_at` not more than 5 minutes in the future; service timestamps must be ordered.
5. `meal_period` restricted to the four values on every write.
6. Demo rows carry `is_demo=true`; `DELETE /api/v1/data/demo` removes only those rows.

## 4. Migrations

```bash
cd backend
alembic upgrade head          # apply migrations (SQLite or PostgreSQL)
alembic revision --autogenerate -m "change description"   # after editing models
alembic downgrade -1          # roll back one revision
```

Revisions: `0001_initial_schema.py` and `0002_model_training_runs.py` (generated by Alembic
autogenerate from the models, explicit `create_table`/index statements and reversible
`downgrade`s). Verified with `alembic upgrade head` on a fresh SQLite database *and* on PostgreSQL 16:
12 application tables plus `alembic_version` at revision `0002`.

Local development may also rely on `Base.metadata.create_all` through the API startup hook and
`python scripts/init_db.py`; Alembic remains authoritative for deployed environments.

## 5. Volume in demo mode

60 simulated operating days produce roughly:

| Table | Rows |
|---|---|
| queue_observations | 521 |
| service_records | 1 040 |
| food_preparation | 832 |
| meal_sales | 832 |
| food_waste | 832 |
| menus | 64 |

SQLite handles this instantly; PostgreSQL comfortably at much larger scale.
