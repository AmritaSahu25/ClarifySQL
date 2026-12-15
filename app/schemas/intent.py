"""Phase 4 intent and ambiguity policy contracts."""
from datetime import date
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from app.llm.models import Contract


class Metric(StrEnum):
    CUSTOMER_SPEND = "customer_spend"
    REGISTERED_CUSTOMERS = "registered_customers"
    REVENUE = "revenue"
    ORDERS_PLACED = "orders_placed"
    COMPLETED_ORDERS = "completed_orders"
    CANCELLED_ORDERS = "cancelled_orders"
    AVERAGE_ORDER_VALUE = "average_order_value"
    REPEAT_CUSTOMERS = "repeat_customers"
    CATEGORY_REVENUE = "category_revenue"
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
    """Partial intent retains the values already supplied by the user."""

    metric: Metric | None = None
    dimension: Literal["product", "customer", "day", "week", "month", "category"] | None = None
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


class ScopeAmbiguity(Contract):
    field: Literal["period", "grouping", "limit", "confirmation"]


class ClearIntent(Contract):
    status: Literal["clear"] = "clear"
    intent: AnalyticalIntent

    @model_validator(mode="after")
    def require_metric(self) -> Self:
        if self.intent.metric is None:
            raise ValueError("Clear intent requires a metric.")
        if self.intent.dimension == "customer" and (
            self.intent.period is None or self.intent.ranking is None
        ):
            raise ValueError("Customer ranking requires a period and a ranking choice.")
        return self


class AmbiguousIntent(Contract):
    status: Literal["ambiguous"] = "ambiguous"
    intent: AnalyticalIntent
    ambiguity: MetricAmbiguity | ScopeAmbiguity
    remaining: tuple[ScopeAmbiguity, ...] = ()

    @model_validator(mode="after")
    def require_open_fields(self) -> Self:
        fields = [item.field for item in (self.ambiguity, *self.remaining)]
        if len(set(fields)) != len(fields):
            raise ValueError("A field can be requested only once.")
        if (self.intent.metric is None) != (self.ambiguity.field == "metric"):
            raise ValueError("Resolve a missing metric first.")
        if "confirmation" in fields and fields[-1] != "confirmation":
            raise ValueError("Review the interpretation only after all other choices.")
        if "period" in fields and self.intent.period is not None:
            raise ValueError("The period is already known.")
        if "grouping" in fields and self.intent.dimension is not None:
            raise ValueError("The grouping is already known.")
        if "limit" in fields and (self.intent.dimension != "customer" or self.intent.ranking is not None):
            raise ValueError("Only an open customer ranking needs a limit.")
        return self


class UnsupportedIntent(Contract):
    status: Literal["unsupported"] = "unsupported"
    reason: Literal["unavailable_data", "outside_policy"]


IntentAssessment = ClearIntent | AmbiguousIntent | UnsupportedIntent
