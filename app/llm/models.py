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


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON fields.")
    return result


def parse_response(raw: str) -> GenerationResponse:
    """Validate one bounded JSON object without leaking untrusted text on failure."""
    if isinstance(raw, str) and len(raw) <= 65536:
        try:
            payload = json.loads(raw, object_pairs_hook=_unique_fields)
            return GenerationResponse.model_validate(payload)
        except (ValueError, RecursionError):
            pass
    raise ProviderError(ProviderFailure.INVALID_RESPONSE)
