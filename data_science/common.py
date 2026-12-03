"""Shared helpers for the offline data-science modules.

The API and the notebooks read the *same* database through SQLAlchemy; nothing in
``data_science`` writes operational rows except through the API/service layer.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
for path in (str(PROJECT_ROOT), str(BACKEND_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.core.config import settings  # noqa: E402

REPORTS_DIR = PROJECT_ROOT / "data_science" / "reports"
FIGURES_DIR = PROJECT_ROOT / "data_science" / "evaluation" / "figures"
PROCESSED_DIR = PROJECT_ROOT / "data_science" / "datasets" / "processed"

MEAL_PERIODS = ("breakfast", "lunch", "snack", "dinner")


def ensure_directories() -> None:
    for directory in (REPORTS_DIR, FIGURES_DIR, PROCESSED_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def get_engine() -> Engine:
    return create_engine(settings.DATABASE_URL, future=True)


def load_table(table: str, include_demo: bool = True, engine: Engine | None = None) -> pd.DataFrame:
    """Read one table, optionally excluding rows flagged ``is_demo``."""
    engine = engine or get_engine()
    query = f"SELECT * FROM {table}"  # table names come from the fixed call sites below
    frame = pd.read_sql(query, engine)
    if not include_demo and "is_demo" in frame.columns:
        frame = frame[frame["is_demo"] == 0]
    return frame


def load_frames(include_demo: bool = True) -> dict[str, pd.DataFrame]:
    engine = get_engine()
    return {
        "queue_observations": load_table("queue_observations", include_demo, engine),
        "service_records": load_table("service_records", include_demo, engine),
        "meal_sales": load_table("meal_sales", include_demo, engine),
        "food_preparation": load_table("food_preparation", include_demo, engine),
        "food_waste": load_table("food_waste", include_demo, engine),
        "food_items": load_table("food_items", include_demo, engine),
    }


def population_label(include_demo: bool) -> str:
    return "demo + real rows" if include_demo else "real rows only"


def markdown_table(frame: pd.DataFrame) -> str:
    """Render a DataFrame as a GitHub markdown table without extra dependencies."""
    if frame is None or frame.empty:
        return "_No rows._"
    columns = [str(column) for column in frame.columns]
    lines = ["| " + " | ".join(columns) + " |", "|" + "|".join(["---"] * len(columns)) + "|"]
    for _, row in frame.iterrows():
        cells = []
        for column in frame.columns:
            value = row[column]
            if value is None:
                cells.append("")
            elif isinstance(value, float):
                cells.append("" if math.isnan(value) else f"{value:.4f}".rstrip("0").rstrip("."))
            else:
                cells.append(str(value).replace("|", "\\|"))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)
