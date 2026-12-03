"""Small shared helpers (timezone normalisation, JSON coercion)."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def local_today() -> date:
    """Calendar date in the server's timezone — the canteen's operational day.

    Date-only columns (menu, sales, preparation, waste) are calendar dates chosen by
    staff, so they must be compared against the local date, not the UTC one; otherwise
    a canteen east of UTC sees "today" disappear for the first hours after midnight.
    """
    return datetime.now().date()


def ensure_utc(value: datetime | None) -> datetime | None:
    """SQLite drops tzinfo; treat naive values as UTC so comparisons stay valid."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def iso(value: datetime | date | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        aware = ensure_utc(value)
        return aware.isoformat().replace("+00:00", "Z") if aware else None
    return value.isoformat()


def dumps(payload: Any) -> str:
    return json.dumps(payload, default=str, sort_keys=True)


def loads(raw: str | None) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def safe_div(numerator: float, denominator: float, default: float = 0.0) -> float:
    return numerator / denominator if denominator else default
