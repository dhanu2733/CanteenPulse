# CanteenPulse — Database Design

Default development engine: **SQLite** (`sqlite:///./canteen_pulse.db`).
Production: **PostgreSQL 16** via `DATABASE_URL`. All models are dialect-neutral
(SQLAlchemy 2.0 typed declarative); no SQLite-only types are used, `DateTime(timezone=True)`
throughout.

## 1. ER diagram

```
users ─────┐                        canteens ─────────────────────────────┐
  │ 1      │                            │ 1                              │
  │        │ created_by                 ├──< food_items                   │
  │        ▼                            │        │ 1                      │
  │  queue_observations ────────────────┤        ├──< menus               │
  │  audit_logs                         │        ├──< food_preparation    │
  │                                     │        ├──< meal_sales          │
  └──< prediction_history ──────────────┤        └──< food_waste          │
                                        ├──< service_records             │
                                        └──< prediction_history          │
```

## 2. Tables

### `users`
| Column | Type | Constraints |
|---|---|---|
| id | int | PK |
| email | varchar(255) | unique, not null, indexed |
| hashed_password | varchar(255) | not null (`pbkdf2_sha256$iterations$salt$hash`) |
| full_name | varchar(120) | not null |
| role | varchar(20) | not null, default `student`, check in {admin, student} |
| is_active | bool | default true |
| created_at / updated_at | timestamptz | server defaults |

### `canteens`
`id` PK · `name` unique · `location` · `opening_time` (varchar HH:MM) · `closing_time` ·
`is_active` · `created_at`.

### `food_items`
`id` PK · `canteen_id` FK→canteens (CASCADE) · `name` · `category` (breakfast/main/snack/beverage/dessert) ·
`price` Numeric(10,2) · `is_vegetarian` bool · `is_active` bool · `created_at`.
Unique (`canteen_id`,`name`). Index (`canteen_id`,`is_active`).

### `menus`
`id` PK · `canteen_id` FK · `food_item_id` FK · `date` (Date) · `meal_period`
(breakfast/lunch/snack/dinner) · `is_available` bool · `price_override` Numeric nullable ·
`created_at`. Unique (`food_item_id`,`date`,`meal_period`). Index (`date`,`meal_period`).

### `queue_observations` — training source for **remaining** wait
| Column | Type | Notes |
|---|---|---|
| id | int | PK |
| canteen_id | FK→canteens | indexed |
| observed_at | timestamptz | indexed (with canteen) |
| queue_length | int ≥0 | people ahead of a new arrival |
| active_counters | int ≥1 | |
| available_staff | int ≥0 | |
| recent_avg_service_time_sec | float >0 | rolling mean service time |
| order_complexity | varchar(10) | simple / mixed / complex |
| meal_period | varchar(12) | |
| remaining_wait_seconds | int nullable | **label** — measured forward wait for this snapshot |
| source | varchar(12) | manual / sensor / import / demo |
| notes | varchar(255) | |
| is_demo | bool | default false |
| created_by | FK→users nullable | |
| created_at | timestamptz | |

Indexes: (`canteen_id`,`observed_at`), (`is_demo`).

### `service_records` — historical **total** wait
`id` · `canteen_id` FK · `arrived_at` · `service_start_at` · `service_completed_at` ·
`order_size` int · `meal_period` · `counter_id` varchar(20) · `operational_phase`
(`before`/`after`/NULL, used for the hypothesis test) · `is_demo` · `created_at`.
Indexes: (`canteen_id`,`arrived_at`), (`operational_phase`).
Derived (never stored twice): `wait = service_start_at − arrived_at`,
`service = service_completed_at − service_start_at`.

### `food_preparation`
`id` · `canteen_id` · `food_item_id` · `date` · `meal_period` · `quantity_prepared` int ≥0 ·
`is_demo` · `created_at`. Unique (`food_item_id`,`date`,`meal_period`).

### `meal_sales`
`id` · `canteen_id` · `food_item_id` · `date` · `meal_period` · `quantity_sold` int ≥0 ·
`unit_price` Numeric · `is_demo` · `created_at`. Unique (`food_item_id`,`date`,`meal_period`).

### `food_waste`
`id` · `canteen_id` · `food_item_id` · `date` · `meal_period` · `quantity_leftover` int ≥0 ·
`quantity_discarded` int ≥0 · `quantity_donated` int ≥0 · `is_demo` · `created_at`.
Rule `quantity_discarded + quantity_donated ≤ quantity_leftover` enforced in the service layer.
Unique (`food_item_id`,`date`,`meal_period`).

### `prediction_history`
`id` · `canteen_id` nullable · `prediction_type` (queue_wait/demand/crowd) · `model_name` ·
`model_version` · `input_payload` JSON/Text · `output_payload` JSON/Text · `is_fallback` bool ·
`user_id` nullable · `created_at` (indexed).

### `audit_logs`
`id` · `user_id` FK nullable · `user_email` snapshot · `action` · `entity` · `entity_id` ·
`details` JSON/Text · `ip_address` · `created_at` (indexed).

## 3. Key integrity rules (enforced at API/service layer)

1. `food_preparation.quantity_prepared ≥ meal_sales.quantity_sold` for the same key — violation
   returns `400` with a message naming both values.
2. `food_waste`: `discarded + donated ≤ leftover`; `leftover` is never treated as discarded.
3. Wait labels: `queue_observations.remaining_wait_seconds` is the only regression target;
   `service_records` waits feed statistics and the baseline average.
4. `observed_at` may not be in the future by more than 5 minutes (clock-skew tolerance).
5. `meal_period` values restricted to the enum above on every write.
6. Demo rows: `is_demo=true`; only `/data/demo` (DELETE) removes them, and it filters on the flag.

## 4. Migration strategy

* `backend/alembic.ini` + `backend/migrations/env.py` read `DATABASE_URL` from settings.
* Initial revision: `migrations/versions/0001_initial_schema.py` (explicit `create_table` calls,
  reversible `downgrade`).
* `alembic upgrade head` for both SQLite and PostgreSQL; dev may also rely on
  `Base.metadata.create_all` via the startup hook and `scripts/init_db.py`.

## 5. Volume estimates for demo mode

60 operating days · 2 meal periods · 32 observations/day ≈ **1.9k observations**;
≈ **14k service records**; 8 items × 2 periods × 60 days ≈ **960 sales/preparation/waste rows**.
SQLite handles this instantly; PostgreSQL comfortably.
