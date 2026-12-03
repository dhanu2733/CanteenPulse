"""Create the Jupyter notebooks for exploratory analysis and modelling.

The notebooks are thin, reproducible wrappers around the modules in
``data_science`` — the same code the API and the CLI scripts use, so results
cannot drift apart.

Usage::

    python scripts/make_notebooks.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK_DIR = ROOT / "data_science" / "notebooks"

try:
    import nbformat
    from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook
except ImportError:  # pragma: no cover
    print("nbformat is required: pip install nbformat")
    sys.exit(1)


EDA_CELLS = [
    new_markdown_cell(
        "# CanteenPulse — Exploratory Data Analysis\n\n"
        "Reads the **same database** the API serves. Demo rows are labelled; the population is "
        "reported in every output.\n\n"
        "Run from the repository root with Jupyter Lab/Notebook."
    ),
    new_code_cell(
        "import matplotlib\nmatplotlib.use('Agg')\n"
        "import pandas as pd\n\n"
        "from data_science.common import load_frames, population_label\n"
        "from data_science.preprocessing.cleaning import (\n"
        "    clean_queue_observations, clean_service_records, merge_sales_and_waste, quality_table,\n"
        ")\n\n"
        "INCLUDE_DEMO = True\n"
        "frames = load_frames(include_demo=INCLUDE_DEMO)\n"
        "print(population_label(INCLUDE_DEMO))\n"
        "quality_table(frames)"
    ),
    new_markdown_cell("## Cleaned datasets\nRange checks, duplicate removal and time features are applied here."),
    new_code_cell(
        "queue, queue_report = clean_queue_observations(frames['queue_observations'])\n"
        "service, service_report = clean_service_records(frames['service_records'])\n"
        "merged, merged_report = merge_sales_and_waste(frames)\n"
        "print(queue_report); print(service_report); print(merged_report)"
    ),
    new_markdown_cell("## Queue behaviour"),
    new_code_cell(
        "queue.groupby('observed_hour')['queue_length'].agg(['count', 'mean', 'max']).round(2)"
    ),
    new_code_cell(
        "queue.dropna(subset=['remaining_wait_seconds'])[\n"
        "    ['queue_length', 'remaining_wait_seconds', 'active_counters', 'recent_avg_service_time_sec']\n"
        "].corr().round(2)"
    ),
    new_markdown_cell("## Waiting time by meal period"),
    new_code_cell(
        "service.groupby('meal_period')['wait_minutes'].agg(['count', 'mean', 'median', 'std']).round(2)"
    ),
    new_markdown_cell("## Sales, surplus and waste"),
    new_code_cell(
        "merged.groupby(['name', 'meal_period']).agg(\n"
        "    prepared=('quantity_prepared', 'sum'),\n"
        "    sold=('quantity_sold', 'sum'),\n"
        "    leftover=('quantity_leftover', 'sum'),\n"
        "    discarded=('quantity_discarded', 'sum'),\n"
        "    waste_pct=('waste_pct', 'mean'),\n"
        ").round(2).sort_values('waste_pct', ascending=False).head(10)"
    ),
    new_markdown_cell(
        "## Figures\n"
        "`python -m data_science.eda.eda` writes the PNG figures used in the report to "
        "`data_science/evaluation/figures/`."
    ),
    new_code_cell(
        "from data_science.eda.eda import run_eda\n"
        "run_eda(include_demo=INCLUDE_DEMO)['findings']"
    ),
]

ML_CELLS = [
    new_markdown_cell(
        "# Statistical inference and model comparison\n\n"
        "Runs the same services the API exposes: descriptive statistics, Welch's before/after "
        "test, crowd classification, K-means patterns and the wait/demand trainers."
    ),
    new_code_cell(
        "from app.database.session import SessionLocal\n"
        "from app.services import statistics_service, ml_service, demand_service\n\n"
        "db = SessionLocal()\n"
        "INCLUDE_DEMO = True"
    ),
    new_markdown_cell("## Descriptive statistics"),
    new_code_cell(
        "report = statistics_service.descriptive_report(db, include_demo=INCLUDE_DEMO)\n"
        "for name, payload in report['variables'].items():\n"
        "    print(name, payload['unit'], payload['stats'])"
    ),
    new_markdown_cell("## Before/after hypothesis test"),
    new_code_cell(
        "inference = statistics_service.inference_report(db, include_demo=INCLUDE_DEMO)\n"
        "inference['status'], inference.get('test'), inference.get('interpretation')"
    ),
    new_markdown_cell("## Train the remaining-wait regression and inspect test metrics"),
    new_code_cell(
        "wait_training = ml_service.train_wait_model(db, include_demo=INCLUDE_DEMO)\n"
        "wait_training['status'], wait_training.get('models'), wait_training.get('selected_model')"
    ),
    new_markdown_cell(
        "A candidate model is promoted only if its test MAE beats the historical-mean baseline."
    ),
    new_markdown_cell("## Crowd classification metrics"),
    new_code_cell(
        "crowd = ml_service.crowd_classification(db, include_demo=INCLUDE_DEMO)\n"
        "crowd['status'], crowd.get('models'), crowd.get('circularity_note')"
    ),
    new_markdown_cell("## Operating patterns"),
    new_code_cell(
        "ml_service.operating_patterns(db, include_demo=INCLUDE_DEMO)"
    ),
    new_markdown_cell("## Meal-demand forecast for the next lunch service"),
    new_code_cell(
        "from datetime import date, timedelta\n"
        "demand_service.predict_demand(db, target_date=date.today() + timedelta(days=1),\n"
        "                              meal_period='lunch', include_demo=INCLUDE_DEMO,\n"
        "                              record_history=False)"
    ),
    new_code_cell("db.close()"),
]


def write_notebook(path: Path, cells) -> None:
    notebook = new_notebook(cells=cells, metadata={"kernelspec": {"name": "python3", "display_name": "Python 3"}})
    nbformat.write(notebook, path)
    nbformat.validate(notebook)
    print(f"wrote {path.relative_to(ROOT)}")


def main() -> None:
    NOTEBOOK_DIR.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT / "backend"))
    write_notebook(NOTEBOOK_DIR / "01_eda.ipynb", EDA_CELLS)
    write_notebook(NOTEBOOK_DIR / "02_statistics_and_ml.ipynb", ML_CELLS)


if __name__ == "__main__":
    main()
