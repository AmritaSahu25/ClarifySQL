"""Phase 4 intent and ambiguity policy contracts."""
from datetime import date
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from app.llm.models import Contract


class Metric(StrEnum):
    REGISTERED_CUSTOMERS = "registered_customers"
    REVENUE = "revenue"
    ORDERS_PLACED = "orders_placed"
    COMPLETED_ORDERS = "completed_orders"
    UNITS_SOLD = "units_sold"
    PRODUCT_REVENUE = "product_revenue"
    PRODUCT_ORDER_COUNT = "product_order_count"


class DateRange(Contract):
    """Inclusive start and exclusive end in the glossary's reporting calendar."""

    start: date
    end: date
    timezone: Literal["Asia/Kolkata"] = "Asia/Kolkata"

    @model_validator(mode="after")
    def check_order(self) -> Self:
        if self.start >= self.end:
            raise ValueError("The reporting period must have positive length.")
        return self


class IntentFilters(Contract):
    category: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = None


class Ranking(Contract):
    direction: Literal["descending"] = "descending"
    limit: Annotated[int, Field(gt=0)] | None = None
    include_cutoff_ties: bool = False


class AnalyticalIntent(Contract):
    """A partial intent may leave the metric undecided."""

    metric: Metric | None = None
    dimension: Literal["product", "month"] | None = None
    filters: IntentFilters = Field(default_factory=IntentFilters)
    period: DateRange | None = None
    ranking: Ranking | None = None


class MetricAmbiguity(Contract):
    field: Literal["metric"] = "metric"
    reason: Literal["missing_metric", "conflicting_metrics"]
    choices: Annotated[tuple[Metric, ...], Field(min_length=2)]

    @model_validator(mode="after")
    def check_choices(self) -> Self:
        if len(set(self.choices)) != len(self.choices):
            raise ValueError("Metric choices must be distinct.")
        return self


class ClearIntent(Contract):
    status: Literal["clear"] = "clear"
    intent: AnalyticalIntent

    @model_validator(mode="after")
    def require_metric(self) -> Self:
        if self.intent.metric is None:
            raise ValueError("Clear intent requires a metric.")
        return self


class AmbiguousIntent(Contract):
    status: Literal["ambiguous"] = "ambiguous"
    intent: AnalyticalIntent
    ambiguity: MetricAmbiguity

    @model_validator(mode="after")
    def require_open_metric(self) -> Self:
        if self.intent.metric is not None:
            raise ValueError("An ambiguous metric must remain undecided.")
        return self


class UnsupportedIntent(Contract):
    status: Literal["unsupported"] = "unsupported"
    reason: Literal["unavailable_data", "outside_policy"]


IntentAssessment = ClearIntent | AmbiguousIntent | UnsupportedIntent
