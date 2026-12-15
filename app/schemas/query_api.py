"""Public request and response contracts for the candidate-only query API."""
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from app.llm.models import Contract
from app.schemas.clarification import PendingClarification, UnresolvedClarification
from app.schemas.intent import AnalyticalIntent, UnsupportedIntent
from app.schemas.sql_generation import SQLGenerationResult
from app.services.sql_validation import RejectionReason


class QueryRequest(Contract):
    question: str = Field(min_length=1, max_length=2000, repr=False)


class SessionRequest(Contract):
    session_id: UUID = Field(strict=False, repr=False)


class ReplyRequest(SessionRequest):
    question_id: UUID = Field(strict=False)
    answer: str = Field(max_length=200, repr=False)


class PendingResponse(Contract):
    status: Literal["pending"] = "pending"
    session_id: UUID = Field(repr=False)
    clarification: PendingClarification


class IntentReadyResponse(Contract):
    status: Literal["intent_ready"] = "intent_ready"
    intent: AnalyticalIntent


class CandidateResponse(Contract):
    status: Literal["candidate", "provider_unsupported"]
    intent: AnalyticalIntent
    result: SQLGenerationResult


class ExecutedResponse(Contract):
    status: Literal["executed"] = "executed"
    intent: AnalyticalIntent
    columns: tuple[str, ...]
    rows: tuple[tuple[str | bool | int | float | Decimal | datetime | date | None, ...], ...] = Field(repr=False)
    truncated: bool


class RejectedResponse(Contract):
    status: Literal["rejected"] = "rejected"
    intent: AnalyticalIntent
    reason: RejectionReason


QueryResponse = Annotated[
    PendingResponse | IntentReadyResponse | CandidateResponse | ExecutedResponse | RejectedResponse
    | UnresolvedClarification | UnsupportedIntent,
    Field(discriminator="status"),
]
