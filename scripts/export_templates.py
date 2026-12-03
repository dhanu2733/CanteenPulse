"""Write the CSV collection templates into ``sample_data/templates/``.

The team can fill these in at the counter and import them through
``POST /api/v1/data/import`` (or the dashboard's Data Management page).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services import data_service  # noqa: E402

EXAMPLES = {
    "queue_observations": (
        "canteen_id,observed_at,queue_length,active_counters,available_staff,"
        "recent_avg_service_time_sec,order_complexity,meal_period,remaining_wait_minutes,source,notes\n"
        "1,2026-11-16T12:30:00Z,18,3,5,42.5,mixed,lunch,7.5,manual,lunch rush\n"
    ),
    "service_records": (
        "canteen_id,arrived_at,service_start_at,service_completed_at,order_size,meal_period,"
        "counter_id,operational_phase\n"
        "1,2026-11-16T12:31:00Z,2026-11-16T12:38:30Z,2026-11-16T12:40:00Z,2,lunch,C1,before\n"
    ),
    "food_preparation": "canteen_id,food_item_id,date,meal_period,quantity_prepared\n1,1,2026-11-16,lunch,120\n",
    "meal_sales": "canteen_id,food_item_id,date,meal_period,quantity_sold,unit_price\n1,1,2026-11-16,lunch,108,70.00\n",
    "food_waste": (
        "canteen_id,food_item_id,date,meal_period,quantity_leftover,quantity_discarded,quantity_donated\n"
        "1,1,2026-11-16,lunch,12,6,4\n"
    ),
}


def main() -> None:
    target = ROOT / "sample_data" / "templates"
    target.mkdir(parents=True, exist_ok=True)
    for kind in data_service.CSV_HEADERS:
        (target / f"{kind}_template.csv").write_text(data_service.template_csv(kind), encoding="utf-8")
        (target / f"{kind}_example.csv").write_text(EXAMPLES[kind], encoding="utf-8")
        print(f"wrote {kind}_template.csv and {kind}_example.csv")
    print(f"\nTemplates written to {target}")


if __name__ == "__main__":
    main()
