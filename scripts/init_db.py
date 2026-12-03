"""Create database tables (and a default canteen) without loading demo data."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.database.session import SessionLocal, init_db  # noqa: E402
from app.models import Canteen  # noqa: E402


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        if db.scalar(select(Canteen).where(Canteen.id == 1)) is None:
            db.add(
                Canteen(
                    id=1,
                    name="Main Canteen",
                    location="Campus centre",
                    opening_time="08:00",
                    closing_time="21:00",
                )
            )
            db.commit()
            print("Created default canteen (id=1).")
        else:
            print("Default canteen already present.")
    finally:
        db.close()
    print(f"Database ready at {settings.DATABASE_URL}")
    print("Next: python scripts/seed_demo.py   (loads labelled demo data)")
    print("      uvicorn app.main:app --reload  (run inside backend/)")


if __name__ == "__main__":
    main()
