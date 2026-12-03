"""Queue observation, prediction and service-record schemas."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MealPeriod = Literal["breakfast", "lunch", "snack", "dinner"]
OrderComplexity = Literal["simple", "mixed", "complex"]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class _QueueConditions(BaseModel):
    canteen_id: int = Field(default=1, ge=1)
    queue_length: int = Field(ge=0, le=500, description="People waiting ahead of a new arrival")
    active_counters: int = Field(ge=1, le=20)
    available_staff: int = Field(ge=0, le=50)
    recent_avg_service_time_sec: float = Field(gt=0, le=900, default=45.0)
    order_complexity: OrderComplexity = "mixed"
    meal_period: MealPeriod = "lunch"
    at_time: datetime | None = Field(
        default=None, description="Moment the conditions describe (defaults to now)"
    )

    @model_validator(mode="after")
    def _staff_plausibility(self):
        if self.available_staff > 0 and self.active_counters > self.available_staff + 5:
            raise ValueError(
                "active_counters cannot exceed available_staff by more than 5 (implausible staffing)"
            )
        if self.at_time is not None:
            moment = self.at_time if self.at_time.tzinfo else self.at_time.replace(tzinfo=timezone.utc)
            if moment > _utcnow() + timedelta(minutes=5):
                raise ValueError("at_time may not be more than 5 minutes in the future")
        return self


class QueuePredictRequest(_QueueConditions):
    """Stateless prediction request — no data is stored except an audit/history row."""


class ObservationCreate(_QueueConditions):
    observed_at: datetime | None = None
    remaining_wait_minutes: float | None = Field(
        default=None,
        ge=0,
        le=180,
        description="Measured forward wait for this snapshot (training label). Do not set from memory.",
    )
    source: Literal["manual", "sensor", "import"] = "manual"
    notes: str | None = Field(default=None, max_length=255)

    @field_validator("notes")
    @classmethod
    def _trim(cls, value: str | None) -> str | None:
        return value.strip() if value else value

    @model_validator(mode="after")
    def _observed_at_not_future(self):
        if self.resolved_observed_at() > _utcnow() + timedelta(minutes=5):
            raise ValueError("observed_at may not be more than 5 minutes in the future")
        return self

    def resolved_observed_at(self) -> datetime:
        moment = self.observed_at or self.at_time or _utcnow()
        return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


class ObservationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    canteen_id: int
    observed_at: datetime
    queue_length: int
    active_counters: int
    available_staff: int
    recent_avg_service_time_sec: float
    order_complexity: str
    meal_period: str
    remaining_wait_seconds: int | None
    source: str
    notes: str | None
    is_demo: bool
    created_at: datetime


class PredictResponse(BaseModel):
    estimated_remaining_wait_seconds: int
    estimated_remaining_wait_minutes: float
    confidence_lower_seconds: int
    confidence_upper_seconds: int
    crowd_level: str
    label_rule: str
    model_name: str
    model_version: str
    is_fallback: bool
    n_training_samples: int
    prediction_timestamp: datetime
    inputs_echo: dict


class ServiceRecordCreate(BaseModel):
    canteen_id: int = Field(default=1, ge=1)
    arrived_at: datetime
    service_start_at: datetime
    service_completed_at: datetime
    order_size: int = Field(default=1, ge=1, le=20)
    meal_period: MealPeriod = "lunch"
    counter_id: str = Field(default="C1", max_length=20)
    operational_phase: Literal["before", "after"] | None = Field(
        default=None,
        description="Baseline or post-intervention period; used by the hypothesis test",
    )

    @model_validator(mode="after")
    def _chronology(self):
        if not (self.arrived_at <= self.service_start_at <= self.service_completed_at):
            raise ValueError(
                "timestamps must satisfy arrived_at <= service_start_at <= service_completed_at"
            )
        if (self.service_start_at - self.arrived_at) > timedelta(hours=4):
            raise ValueError("waiting time exceeds 4 hours — check the timestamps")
        return self


class ServiceRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    canteen_id: int
    arrived_at: datetime
    service_start_at: datetime
    service_completed_at: datetime
    order_size: int
    meal_period: str
    counter_id: str
    operational_phase: str | None
    is_demo: bool
    created_at: datetime
