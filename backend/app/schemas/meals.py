"""Menu, sales, preparation, waste and demand-forecast schemas."""

from __future__ import annotations

from datetime import date as DateType, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MealPeriod = Literal["breakfast", "lunch", "snack", "dinner"]
Category = Literal["breakfast", "main", "snack", "beverage", "dessert"]


def _today() -> DateType:
    """Local calendar date; date-only columns must not be defaulted from UTC."""
    return datetime.now().date()


class FoodItemCreate(BaseModel):
    canteen_id: int = Field(default=1, ge=1)
    name: str = Field(min_length=2, max_length=120)
    category: Category = "main"
    price: float | None = Field(default=None, ge=0, le=10000)
    is_vegetarian: bool = True
    meal_periods: list[MealPeriod] | None = Field(
        default=None, description="Optionally publish the item on today's menu for these periods"
    )
    date: DateType | None = None
    is_available: bool = True

    @field_validator("name")
    @classmethod
    def _trim(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("name must not be blank")
        return value


class FoodItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    category: Category | None = None
    price: float | None = Field(default=None, ge=0, le=10000)
    is_vegetarian: bool | None = None
    is_active: bool | None = None
    # menu-level updates (needs date + meal_period)
    date: DateType | None = None
    meal_period: MealPeriod | None = None
    is_available: bool | None = None
    price_override: float | None = Field(default=None, ge=0, le=10000)

    @model_validator(mode="after")
    def _menu_fields_together(self):
        menu_fields = {"is_available", "price_override", "meal_period"}
        touched = menu_fields & self.model_fields_set
        if touched and not (self.date and self.meal_period):
            raise ValueError("updating menu availability requires both date and meal_period")
        return self


class FoodItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    canteen_id: int
    name: str
    category: str
    price: float | None
    is_vegetarian: bool
    is_active: bool


class MenuEntryRead(BaseModel):
    """A menu row joined with its food item (``menu_id`` is null when unpublished)."""

    model_config = ConfigDict(from_attributes=True)

    menu_id: int | None
    date: DateType
    meal_period: str
    food_item_id: int
    name: str
    category: str
    price: float | None
    is_available: bool
    is_vegetarian: bool
    quantity_prepared: int | None = None
    quantity_sold: int | None = None


class PreparationCreate(BaseModel):
    canteen_id: int = Field(default=1, ge=1)
    food_item_id: int = Field(ge=1)
    date: DateType = Field(default_factory=_today)
    meal_period: MealPeriod = "lunch"
    quantity_prepared: int = Field(ge=0, le=5000)


class SaleCreate(BaseModel):
    canteen_id: int = Field(default=1, ge=1)
    food_item_id: int = Field(ge=1)
    date: DateType = Field(default_factory=_today)
    meal_period: MealPeriod = "lunch"
    quantity_sold: int = Field(ge=0, le=5000)
    unit_price: float | None = Field(default=None, ge=0, le=10000)


class WasteCreate(BaseModel):
    canteen_id: int = Field(default=1, ge=1)
    food_item_id: int = Field(ge=1)
    date: DateType = Field(default_factory=_today)
    meal_period: MealPeriod = "lunch"
    quantity_leftover: int = Field(ge=0, le=5000)
    quantity_discarded: int = Field(ge=0, le=5000)
    quantity_donated: int = Field(default=0, ge=0, le=5000)

    @model_validator(mode="after")
    def _accounting(self):
        if self.quantity_discarded + self.quantity_donated > self.quantity_leftover:
            raise ValueError(
                "discarded + donated cannot exceed leftover; leftover is remaining food, "
                "not automatically waste"
            )
        return self


class DemandPredictRequest(BaseModel):
    canteen_id: int = Field(default=1, ge=1)
    date: DateType = Field(default_factory=lambda: _today() + timedelta(days=1))
    meal_period: MealPeriod = "lunch"
    include_demo: bool = Field(
        default=True, description="Include rows flagged is_demo; never mix populations silently"
    )


class DemandItemForecast(BaseModel):
    food_item_id: int
    food_item_name: str
    predicted_portions: int
    baseline_portions: int
    method: str
    is_fallback: bool
    stockout_days_last_14: int
    recommended_prepare: int
    confidence_lower: int
    confidence_upper: int


class DemandForecastResponse(BaseModel):
    canteen_id: int
    date: DateType
    meal_period: str
    items: list[DemandItemForecast]
    total_predicted_portions: int
    model_version: str
    is_fallback: bool
    note: str
