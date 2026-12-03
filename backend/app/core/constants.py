"""Shared domain constants and documented classification rules."""

from __future__ import annotations

MEAL_PERIODS: tuple[str, ...] = ("breakfast", "lunch", "snack", "dinner")

ROLES: tuple[str, ...] = ("admin", "student")

ORDER_COMPLEXITY_FACTORS: dict[str, float] = {
    "simple": 1.0,
    "mixed": 1.15,
    "complex": 1.35,
}

OBSERVATION_SOURCES: tuple[str, ...] = ("manual", "sensor", "import", "demo")

# Crowd labels are *derived* from the expected remaining wait, never hand-labelled.
# These thresholds are the documented rule exposed by the API in `label_rule`.
CROWD_LOW_MAX_SECONDS = 300
CROWD_MODERATE_MAX_SECONDS = 600
CROWD_LABEL_RULE = (
    f"remaining wait < {CROWD_LOW_MAX_SECONDS}s -> 'low'; "
    f"< {CROWD_MODERATE_MAX_SECONDS}s -> 'moderate'; otherwise 'high'"
)


def crowd_level_for_wait(wait_seconds: float) -> str:
    """Map an expected remaining wait (seconds) to a documented crowd label."""
    if wait_seconds < CROWD_LOW_MAX_SECONDS:
        return "low"
    if wait_seconds < CROWD_MODERATE_MAX_SECONDS:
        return "moderate"
    return "high"


CSV_KINDS: tuple[str, ...] = (
    "queue_observations",
    "service_records",
    "food_preparation",
    "meal_sales",
    "food_waste",
)
