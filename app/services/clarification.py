"""Advance a clarification from caller-supplied state without I/O."""
from uuid import uuid4

from app.schemas.clarification import (
    MAX_CLARIFICATION_TURNS, ClarificationOption, ClarificationQuestion,
    ClarificationReply, ClarificationState, PendingClarification, UnresolvedClarification,
)
from app.schemas.intent import AmbiguousIntent, ClearIntent, Metric
from app.services.intent_analyzer import assess_intent

_METRIC_LABELS = {
    Metric.UNITS_SOLD: "Units sold",
    Metric.PRODUCT_REVENUE: "Product revenue",
    Metric.PRODUCT_ORDER_COUNT: "Distinct completed orders",
}


def start_clarification(question: str) -> ClarificationState:
    """Pass through clear or unsupported intent, or open one metric question."""
    assessment = assess_intent(question)
    if not isinstance(assessment, AmbiguousIntent):
        return assessment

    options = tuple(
        ClarificationOption(value=metric, label=_METRIC_LABELS[metric])
        for metric in assessment.ambiguity.choices
    )
    labels = " or ".join(option.label.lower() for option in options)
    return PendingClarification(
        assessment=assessment,
        question=ClarificationQuestion(
            id=uuid4(), text=f"Should I rank products by {labels}?", options=options,
        ),
        turn=1,
    )


def apply_reply(state: ClarificationState, reply: ClarificationReply) -> ClarificationState:
    """Apply one current reply. Stale replies leave the state and turn budget intact."""
    if not isinstance(state, PendingClarification) or reply.question_id != state.question.id:
        return state

    answer = " ".join(reply.answer.casefold().split())
    for option in state.question.options:
        if answer in (option.value.value, option.label.casefold()):
            return ClearIntent(intent=state.assessment.intent.model_copy(update={"metric": option.value}))

    if state.turn == MAX_CLARIFICATION_TURNS:
        return UnresolvedClarification(intent=state.assessment.intent)

    return PendingClarification(
        assessment=state.assessment,
        question=state.question.model_copy(update={"id": uuid4()}),
        turn=state.turn + 1,
        feedback="invalid_choice",
    )
