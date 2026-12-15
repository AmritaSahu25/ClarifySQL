"""Strict provider inputs and untrusted, structurally validated answers."""

import json
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.llm.exceptions import ProviderError, ProviderFailure


class Contract(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid", frozen=True, str_strip_whitespace=True,
        hide_input_in_errors=True, allow_inf_nan=False,
    )


class GenerationRequest(Contract):
    """Separate application instructions and context from the user's question."""

    system_instruction: str = Field(min_length=1, max_length=32768, repr=False)
    question: str = Field(min_length=1, max_length=2000, repr=False)


Assumption = Annotated[str, StringConstraints(min_length=1, max_length=500)]


class GenerationResponse(Contract):
    """Only these four fields may come from a provider. SQL remains untrusted."""

    status: Literal["candidate", "unsupported"]
    sql: Annotated[str, StringConstraints(min_length=1, max_length=16384)] | None = Field(repr=False)
    interpretation: str = Field(min_length=1, max_length=1000, repr=False)
    assumptions: tuple[Assumption, ...] = Field(max_length=10, repr=False)

    @field_validator("assumptions", mode="before")
    @classmethod
    def freeze_array(cls, value: object) -> object:
        """Accept JSON arrays without retaining a mutable list in a frozen model."""
        return tuple(value) if isinstance(value, list) else value

    @model_validator(mode="after")
    def check_sql_presence(self) -> Self:
        if (self.status == "candidate") != (self.sql is not None):
            raise ValueError("Only a candidate must contain SQL.")
        return self


class IntentProposal(Contract):
    """A constrained report description. No SQL, free-form prompts or session state."""

    report: Literal[
        "top customers", "top customers by total spending", "top customers by orders",
        "top customers by completed orders", "top customers by orders placed",
        "top products", "top products by units sold", "top products by revenue",
        "top products by distinct orders", "sales trends", "revenue trends",
        "units sold trends", "completed orders trends", "recent sales", "recent revenue",
        "revenue", "revenue by category", "average order value", "completed orders",
        "orders placed", "cancelled orders", "repeat customers", "registered customers",
        "unsupported",
    ]
    period: Literal["last month", "last year", "last quarter", "last 30 days"] | None
    grouping: Literal["daily", "weekly", "monthly"] | None
    limit: Annotated[int, Field(ge=1, le=999999)] | None
    category: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = Field(repr=False)

    @model_validator(mode="after")
    def check_scope(self) -> Self:
        if self.limit is not None and not self.report.startswith("top "):
            raise ValueError("Only rankings can have a limit.")
        if self.grouping and not self.report.endswith(" trends"):
            raise ValueError("Time grouping requires a trend.")
        if self.category and not self.report.startswith("top products"):
            raise ValueError("Category filters require a product ranking.")
        if self.period and self.report in ("unsupported", "registered customers", "recent sales", "recent revenue"):
            raise ValueError("Unexpected period for this report.")
        return self


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON fields.")
    return result


def parse_structured[T: Contract](raw: str, schema: type[T]) -> T:
    """Validate one bounded JSON object without leaking untrusted text on failure."""
    if isinstance(raw, str) and len(raw) <= 65536:
        try:
            payload = json.loads(raw, object_pairs_hook=_unique_fields)
            return schema.model_validate(payload)
        except (ValueError, RecursionError):
            pass
    raise ProviderError(ProviderFailure.INVALID_RESPONSE)


def parse_response(raw: str) -> GenerationResponse:
    return parse_structured(raw, GenerationResponse)
