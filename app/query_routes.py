"""FastAPI routes for resolution and candidate inspection."""
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import ValidationError

from app.core.config import LLMConfigurationError
from app.db.schema_extractor import SchemaExtractionError
from app.llm.exceptions import ProviderError
from app.schemas.clarification import ClarificationReply, PendingClarification, UnresolvedClarification
from app.schemas.intent import ClearIntent, UnsupportedIntent
from app.schemas.query_api import (
    CandidateResponse, ExecutedResponse, IntentReadyResponse, PendingResponse, QueryRequest, QueryResponse,
    RejectedResponse, ReplyRequest, SessionRequest,
)
from app.schemas.sql_generation import SQLGenerationResult
from app.services.clarification import start_clarification
from app.services.intent_fallback import IntentFactory
from app.services.query_sessions import QuerySessions, SessionCapacityError, SessionUnavailable, StaleReply
from app.services.sql_executor import ExecutionFailure, QueryResult, SQLExecutionError
from app.services.sql_generator import SQLGenerator
from app.services.sql_validation import RejectionReason, SQLValidationError, validate_sql


class _QueryRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def sanitize_validation(request: Request) -> Response:
            try:
                response = await handler(request)
                response.headers["Cache-Control"] = "no-store"
                return response
            except RequestValidationError:
                raise HTTPException(422, "Invalid query request.") from None

        return sanitize_validation


router = APIRouter(prefix="/queries", tags=["Queries"], route_class=_QueryRoute)
GeneratorFactory = Callable[[], SQLGenerator]


def get_query_sessions(request: Request) -> QuerySessions:
    return request.app.state.query_sessions


def get_candidate_factory(request: Request) -> GeneratorFactory | None:
    """An embedding application can inject an approved factory. Default to offline."""
    return request.app.state.candidate_factory


def get_intent_factory(request: Request) -> IntentFactory | None:
    """Only server-side configuration can enable AI interpretation."""
    return getattr(request.app.state, "intent_factory", None)


IntentDependency = Annotated[IntentFactory | None, Depends(get_intent_factory)]
Sessions = Annotated[QuerySessions, Depends(get_query_sessions)]
CandidateFactory = Annotated[GeneratorFactory | None, Depends(get_candidate_factory)]


Evaluator = Callable[[SQLGenerationResult], QueryResult | None]


def get_evaluator(request: Request) -> Evaluator | None:
    return getattr(request.app.state, "candidate_evaluator", None)


ExecutionDependency = Annotated[Evaluator | None, Depends(get_evaluator)]


def _finish(
    state: ClearIntent | UnresolvedClarification | UnsupportedIntent,
    factory: GeneratorFactory | None,
    evaluator: Evaluator | None,
) -> QueryResponse:
    if not isinstance(state, ClearIntent):
        return state
    if factory is None:
        return IntentReadyResponse(intent=state.intent)

    try:
        result = factory().generate_assisted(state)
    except ProviderError:
        raise HTTPException(502, "Candidate generation failed.") from None
    except (LLMConfigurationError, SchemaExtractionError, ValidationError, OSError):
        raise HTTPException(503, "Candidate generation unavailable.") from None
    if not isinstance(result, SQLGenerationResult):
        raise HTTPException(503, "Candidate generation unavailable.")

    if result.response.sql is not None:
        try:
            if evaluator is None:
                validate_sql(result.response.sql)
            else:
                table = evaluator(result)
                if table is None:
                    raise HTTPException(503, "Query execution unavailable.")
                return ExecutedResponse(intent=state.intent, columns=table.columns,
                                        rows=table.rows, truncated=table.truncated)
        except SQLExecutionError as exc:
            code = {ExecutionFailure.TIMEOUT: 504, ExecutionFailure.RESULT_TOO_LARGE: 422}.get(exc.reason, 503)
            raise HTTPException(code, exc.reason.value) from None
        except SQLValidationError as exc:
            if exc.reason is RejectionReason.POLICY_UNAVAILABLE:
                raise HTTPException(503, "SQL validation unavailable.") from None
            return RejectedResponse(intent=state.intent, reason=exc.reason)
        return CandidateResponse(status="candidate", intent=state.intent, result=result)
    return CandidateResponse(status="provider_unsupported", intent=state.intent, result=result)


@router.post("", response_model=QueryResponse)
def start_query(
    payload: QueryRequest, sessions: Sessions, factory: CandidateFactory, intent_factory: IntentDependency, evaluator: ExecutionDependency,
) -> QueryResponse:
    try:
        state = start_clarification(payload.question, intent_factory=intent_factory)
    except ProviderError:
        raise HTTPException(502, "Intent extraction failed.") from None
    except (LLMConfigurationError, ValidationError, OSError):
        raise HTTPException(503, "Intent extraction unavailable.") from None
    if isinstance(state, PendingClarification):
        try:
            session_id = sessions.open(state)
        except SessionCapacityError:
            raise HTTPException(503, "Clarification capacity reached.") from None
        return PendingResponse(session_id=session_id, clarification=state)
    return _finish(state, factory, evaluator)


@router.post("/clarifications", response_model=QueryResponse)
def reply_to_query(payload: ReplyRequest, sessions: Sessions, factory: CandidateFactory, evaluator: ExecutionDependency) -> QueryResponse:
    try:
        state = sessions.reply(payload.session_id, ClarificationReply(
            question_id=payload.question_id, answer=payload.answer,
        ))
    except SessionUnavailable:
        raise HTTPException(404, "Clarification session unavailable.") from None
    except StaleReply:
        raise HTTPException(409, "Clarification question is no longer current.") from None
    if isinstance(state, PendingClarification):
        return PendingResponse(session_id=payload.session_id, clarification=state)
    return _finish(state, factory, evaluator)


@router.post("/reset", status_code=204, response_class=Response)
def reset_query(payload: SessionRequest, sessions: Sessions) -> Response:
    try:
        sessions.reset(payload.session_id)
    except SessionUnavailable:
        raise HTTPException(404, "Clarification session unavailable.") from None
    return Response(status_code=204)
