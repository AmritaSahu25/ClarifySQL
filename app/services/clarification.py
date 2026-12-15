"""Advance a clarification from caller-supplied state without I/O."""
from uuid import uuid4

from app.schemas.clarification import (
    MAX_CLARIFICATION_TURNS, ClarificationOption, ClarificationQuestion,
    ClarificationReply, ClarificationState, PendingClarification, UnresolvedClarification,
)
from app.schemas.intent import (
    AmbiguousIntent, AnalyticalIntent, ClearIntent, Metric, MetricAmbiguity, Ranking, UnsupportedIntent,
)
from app.services.intent_analyzer import REPORTING_PERIODS, assess_intent
from app.services.intent_fallback import IntentFactory, propose_intent

_METRIC_LABELS = {
    Metric.CUSTOMER_SPEND: "Total spending",
    Metric.COMPLETED_ORDERS: "Completed orders",
    Metric.ORDERS_PLACED: "Orders placed",
    Metric.REVENUE: "Revenue",
    Metric.UNITS_SOLD: "Units sold",
    Metric.PRODUCT_REVENUE: "Product revenue",
    Metric.PRODUCT_ORDER_COUNT: "Distinct completed orders",
}
_SCOPE_PROMPTS = {
    "confirmation": ("Does this AI interpretation match your question?", {
        "confirm": "Yes, use this interpretation", "decline": "No, start over",
    }),
    "period": ("Which reporting period should I use?", {
        "last_month": "Last month", "last_quarter": "Last quarter", "last_year": "Last year",
        "last_30_days": "Last 30 days", "all_history": "All available history",
    }),
    "grouping": ("How should I group the trend?", {
        "day": "Daily", "week": "Weekly", "month": "Monthly",
    }),
    "limit": ("How many customers should I show?", {
        "5": "Top 5", "10": "Top 10", "20": "Top 20", "50": "Top 50", "all": "All customers",
    }),
}


def _prompt(assessment: AmbiguousIntent) -> PendingClarification:
    ambiguity = assessment.ambiguity
    if isinstance(ambiguity, MetricAmbiguity):
        labels = {metric.value: _METRIC_LABELS[metric] for metric in ambiguity.choices}
        dimension = assessment.intent.dimension
        if dimension in ("customer", "product"):
            choices = " or ".join(label.lower() for label in labels.values())
            text = f"Should I rank {dimension}s by {choices}?"
        else:
            text = "Which measure of sales should I use?"
    else:
        text, labels = _SCOPE_PROMPTS[ambiguity.field]
    options = tuple(ClarificationOption(value=value, label=label) for value, label in labels.items())
    return PendingClarification(
        assessment=assessment, question=ClarificationQuestion(id=uuid4(), text=text, options=options),
        turn=1,
    )


def start_clarification(
    question: str, *, intent_factory: IntentFactory | None = None,
) -> ClarificationState:
    """Open only the first unanswered question."""
    assessment = assess_intent(question)
    if intent_factory is not None and isinstance(assessment, UnsupportedIntent) and assessment.reason == "outside_policy":
        assessment = propose_intent(question, intent_factory)
    return _prompt(assessment) if isinstance(assessment, AmbiguousIntent) else assessment


def _advance(assessment: AmbiguousIntent, value: str) -> ClarificationState:
    """Merge an offered value and validate the next state before returning it."""
    field = assessment.ambiguity.field
    if field == "confirmation":
        if value == "decline":
            return UnresolvedClarification(intent=assessment.intent, reason="declined")
        return ClearIntent(intent=assessment.intent)
    data = assessment.intent.model_dump()
    if field == "metric":
        data["metric"] = Metric(value)
    elif field == "period":
        data["period"] = REPORTING_PERIODS[value]
    elif field == "grouping":
        data["dimension"] = value
    else:
        data["ranking"] = Ranking(limit=None if value == "all" else int(value))
    intent = AnalyticalIntent.model_validate(data)
    if not assessment.remaining:
        return ClearIntent(intent=intent)
    return _prompt(AmbiguousIntent(
        intent=intent, ambiguity=assessment.remaining[0], remaining=assessment.remaining[1:],
    ))


def apply_reply(state: ClarificationState, reply: ClarificationReply) -> ClarificationState:
    """Apply one current reply. Stale replies leave the state and turn budget intact."""
    if not isinstance(state, PendingClarification) or reply.question_id != state.question.id:
        return state

    answer = " ".join(reply.answer.casefold().split())
    for option in state.question.options:
        if answer in (option.value, option.label.casefold()):
            return _advance(state.assessment, option.value)

    if state.turn == MAX_CLARIFICATION_TURNS:
        return UnresolvedClarification(intent=state.assessment.intent)

    return PendingClarification(
        assessment=state.assessment,
        question=state.question.model_copy(update={"id": uuid4()}),
        turn=state.turn + 1,
        feedback="invalid_choice",
    )
