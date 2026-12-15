"""Immutable contracts for the offline clarification exchange."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from app.llm.models import Contract
from app.schemas.intent import AmbiguousIntent, AnalyticalIntent, ClearIntent, UnsupportedIntent

MAX_CLARIFICATION_TURNS = 3  # Attempts for the current field, including the initial prompt.


class ClarificationOption(Contract):
    value: str = Field(min_length=1)
    label: str


class ClarificationQuestion(Contract):
    id: UUID
    text: str
    options: Annotated[tuple[ClarificationOption, ...], Field(min_length=2)]


class ClarificationReply(Contract):
    question_id: UUID
    answer: str = Field(max_length=200, repr=False)


class PendingClarification(Contract):
    status: Literal["pending"] = "pending"
    assessment: AmbiguousIntent
    question: ClarificationQuestion
    turn: Annotated[int, Field(ge=1, le=MAX_CLARIFICATION_TURNS)]
    feedback: Literal["invalid_choice"] | None = None


class UnresolvedClarification(Contract):
    status: Literal["unresolved"] = "unresolved"
    reason: Literal["turn_limit", "declined"] = "turn_limit"
    intent: AnalyticalIntent


ClarificationState = ClearIntent | PendingClarification | UnresolvedClarification | UnsupportedIntent
