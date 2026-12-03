"""ORM models for CanteenPulse.

Design notes
------------
* Every table has a surrogate primary key, a timestamptz ``created_at`` and the
  indexes recorded in ``DATABASE_DESIGN.md``.
* ``queue_observations.remaining_wait_seconds`` is the *forward-looking* label used
  to train the wait-time model. ``service_records`` holds historical *total* waits
  (arrival -> service start) used for statistics and the fallback baseline. The two
  quantities are deliberately kept apart.
* ``food_waste.quantity_leftover`` is remaining food; only ``quantity_discarded``
  counts as waste. Potential surplus is computed, never stored as waste.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="student")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Canteen(Base):
    __tablename__ = "canteens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    location: Mapped[str | None] = mapped_column(String(200))
    opening_time: Mapped[str] = mapped_column(String(5), nullable=False, default="08:00")
    closing_time: Mapped[str] = mapped_column(String(5), nullable=False, default="21:00")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class FoodItem(Base):
    __tablename__ = "food_items"
    __table_args__ = (
        UniqueConstraint("canteen_id", "name", name="uq_food_item_canteen_name"),
        Index("ix_food_items_canteen_active", "canteen_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canteen_id: Mapped[int] = mapped_column(
        ForeignKey("canteens.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False, default="main")
    price: Mapped[float | None] = mapped_column(Numeric(10, 2))
    is_vegetarian: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Menu(Base):
    __tablename__ = "menus"
    __table_args__ = (
        UniqueConstraint("food_item_id", "date", "meal_period", name="uq_menu_item_date_period"),
        Index("ix_menus_date_period", "date", "meal_period"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canteen_id: Mapped[int] = mapped_column(
        ForeignKey("canteens.id", ondelete="CASCADE"), nullable=False, index=True
    )
    food_item_id: Mapped[int] = mapped_column(
        ForeignKey("food_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    meal_period: Mapped[str] = mapped_column(String(12), nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    price_override: Mapped[float | None] = mapped_column(Numeric(10, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class QueueObservation(Base):
    __tablename__ = "queue_observations"
    __table_args__ = (
        Index("ix_queue_obs_canteen_observed", "canteen_id", "observed_at"),
        Index("ix_queue_obs_is_demo", "is_demo"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canteen_id: Mapped[int] = mapped_column(
        ForeignKey("canteens.id", ondelete="CASCADE"), nullable=False
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    queue_length: Mapped[int] = mapped_column(Integer, nullable=False)
    active_counters: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    available_staff: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    recent_avg_service_time_sec: Mapped[float] = mapped_column(Float, nullable=False, default=45.0)
    order_complexity: Mapped[str] = mapped_column(String(10), nullable=False, default="mixed")
    meal_period: Mapped[str] = mapped_column(String(12), nullable=False)
    remaining_wait_seconds: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(12), nullable=False, default="manual")
    notes: Mapped[str | None] = mapped_column(String(255))
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ServiceRecord(Base):
    __tablename__ = "service_records"
    __table_args__ = (
        Index("ix_service_records_canteen_arrived", "canteen_id", "arrived_at"),
        Index("ix_service_records_phase", "operational_phase"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canteen_id: Mapped[int] = mapped_column(
        ForeignKey("canteens.id", ondelete="CASCADE"), nullable=False
    )
    arrived_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    service_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    service_completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    order_size: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    meal_period: Mapped[str] = mapped_column(String(12), nullable=False)
    counter_id: Mapped[str] = mapped_column(String(20), nullable=False, default="C1")
    operational_phase: Mapped[str | None] = mapped_column(String(10))
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class FoodPreparation(Base):
    __tablename__ = "food_preparation"
    __table_args__ = (
        UniqueConstraint("food_item_id", "date", "meal_period", name="uq_prep_item_date_period"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canteen_id: Mapped[int] = mapped_column(
        ForeignKey("canteens.id", ondelete="CASCADE"), nullable=False, index=True
    )
    food_item_id: Mapped[int] = mapped_column(
        ForeignKey("food_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    meal_period: Mapped[str] = mapped_column(String(12), nullable=False)
    quantity_prepared: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class MealSale(Base):
    __tablename__ = "meal_sales"
    __table_args__ = (
        UniqueConstraint("food_item_id", "date", "meal_period", name="uq_sale_item_date_period"),
        Index("ix_meal_sales_date_period", "date", "meal_period"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canteen_id: Mapped[int] = mapped_column(
        ForeignKey("canteens.id", ondelete="CASCADE"), nullable=False, index=True
    )
    food_item_id: Mapped[int] = mapped_column(
        ForeignKey("food_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    meal_period: Mapped[str] = mapped_column(String(12), nullable=False)
    quantity_sold: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unit_price: Mapped[float | None] = mapped_column(Numeric(10, 2))
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class FoodWaste(Base):
    __tablename__ = "food_waste"
    __table_args__ = (
        UniqueConstraint("food_item_id", "date", "meal_period", name="uq_waste_item_date_period"),
        Index("ix_food_waste_date", "date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canteen_id: Mapped[int] = mapped_column(
        ForeignKey("canteens.id", ondelete="CASCADE"), nullable=False, index=True
    )
    food_item_id: Mapped[int] = mapped_column(
        ForeignKey("food_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    meal_period: Mapped[str] = mapped_column(String(12), nullable=False)
    quantity_leftover: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quantity_discarded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quantity_donated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class PredictionHistory(Base):
    __tablename__ = "prediction_history"
    __table_args__ = (Index("ix_prediction_history_type_created", "prediction_type", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canteen_id: Mapped[int | None] = mapped_column(ForeignKey("canteens.id", ondelete="SET NULL"))
    prediction_type: Mapped[str] = mapped_column(String(20), nullable=False)
    model_name: Mapped[str] = mapped_column(String(60), nullable=False)
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    input_payload: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    output_payload: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    is_fallback: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ModelTrainingRun(Base):
    """One retraining attempt (scheduled or manual) and what it produced.

    The table exists so retraining is *observable*: administrators can see when a
    run happened, which population it used, whether a model beat the baseline and
    what the resulting artefact version is. A failed run stores its error instead
    of vanishing into a log file.
    """

    __tablename__ = "model_training_runs"
    __table_args__ = (Index("ix_training_runs_started", "started_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model: Mapped[str] = mapped_column(String(40), nullable=False, default="wait")
    trigger_type: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    include_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    n_samples: Mapped[int | None] = mapped_column(Integer)
    n_train: Mapped[int | None] = mapped_column(Integer)
    n_test: Mapped[int | None] = mapped_column(Integer)
    selected_model: Mapped[str | None] = mapped_column(String(60))
    model_version: Mapped[str | None] = mapped_column(String(40))
    beat_baseline: Mapped[bool | None] = mapped_column(Boolean)
    message: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    metrics: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_created", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    user_email: Mapped[str | None] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    entity: Mapped[str | None] = mapped_column(String(60))
    entity_id: Mapped[str | None] = mapped_column(String(60))
    details: Mapped[str | None] = mapped_column(Text)
    ip_address: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
