"""Train the queue-wait and meal-demand models from recorded data.

Usage (repository root)::

    python scripts/train_models.py                 # train both, demo data included
    python scripts/train_models.py --real-only     # ignore is_demo rows
    python scripts/train_models.py --model wait

Artefacts are written to ``data_science/models/artifacts`` (see settings.MODEL_DIR).
A trained model is only promoted when it beats the documented baseline on a
chronological test split; otherwise the baseline stays in service.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database.session import SessionLocal  # noqa: E402
from app.services import demand_service, ml_service  # noqa: E402


def _print_wait(result: dict) -> None:
    print(f"\n[queue wait] status={result['status']} samples={result['n_samples']}/{result['required_samples']}")
    for name, metrics in (result.get("models") or {}).items():
        print(
            f"  {name:<28} MAE={metrics['mae_seconds']:.1f}s  RMSE={metrics['rmse_seconds']:.1f}s  R2={metrics['r2']}"
        )
    print(f"  serving: {result.get('selected_model') or 'baseline fallback'} ({result.get('model_version')})")
    if result.get("message"):
        print(f"  {result['message']}")


def _print_demand(result: dict) -> None:
    print(f"\n[meal demand] status={result['status']} series_trained={result['n_series_trained']}")
    for row in result["series"]:
        metrics = row.get("metrics") or {}
        best = metrics.get(row.get("selected_model") or "historical_mean_baseline")
        if best:
            print(
                f"  item {row['food_item_id']:>2} {row['meal_period']:<9} {row['status']:<13} "
                f"MAE={best['mae_portions']:.1f} portions (n={best['n']})"
            )
        else:
            print(f"  item {row['food_item_id']:>2} {row['meal_period']:<9} {row['status']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Train CanteenPulse models")
    parser.add_argument("--model", choices=["wait", "demand", "all"], default="all")
    parser.add_argument("--real-only", action="store_true", help="Exclude rows flagged is_demo")
    args = parser.parse_args()

    include_demo = not args.real_only
    db = SessionLocal()
    try:
        if args.model in {"wait", "all"}:
            _print_wait(ml_service.train_wait_model(db, include_demo=include_demo))
        if args.model in {"demand", "all"}:
            _print_demand(demand_service.train_demand_models(db, include_demo=include_demo))
    finally:
        db.close()


if __name__ == "__main__":
    main()
