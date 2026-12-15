"""Offline dialogue acceptance cases."""
from datetime import date

import pytest
from pydantic import ValidationError

from app.schemas.clarification import (
    ClarificationReply, PendingClarification, UnresolvedClarification,
)
from app.schemas.intent import ClearIntent, Metric, UnsupportedIntent
from app.services.clarification import apply_reply, start_clarification


def _reply(state: PendingClarification, answer: str) -> ClarificationReply:
    return ClarificationReply(question_id=state.question.id, answer=answer)


def test_clear_and_unsupported_pass_through():
    clear = start_clarification("Revenue by month")
    assert isinstance(clear, ClearIntent)
    assert clear.intent.metric is Metric.REVENUE
    assert isinstance(start_clarification("Total profit"), UnsupportedIntent)


@pytest.mark.parametrize("answer", ["product_revenue", "  PRODUCT   revenue  "])
def test_targeted_question_and_merge(answer):
    pending = start_clarification('Top 3 product ranks in category "Home Audio" last month')
    assert isinstance(pending, PendingClarification)
    assert pending.question.text == (
        "Should I rank products by units sold or product revenue or distinct completed orders?"
    )
    assert tuple(option.value for option in pending.question.options) == (
        Metric.UNITS_SOLD, Metric.PRODUCT_REVENUE, Metric.PRODUCT_ORDER_COUNT,
    )
    assert pending.turn == 1

    resolved = apply_reply(pending, _reply(pending, answer))
    assert isinstance(resolved, ClearIntent)
    assert resolved.intent.metric is Metric.PRODUCT_REVENUE
    partial = pending.assessment.intent
    assert partial.metric is None
    assert resolved.intent.dimension == partial.dimension == "product"
    assert resolved.intent.filters.category == partial.filters.category == "Home Audio"
    assert resolved.intent.period == partial.period
    assert resolved.intent.period.start == date(2025, 12, 1)
    assert resolved.intent.period.end == date(2026, 1, 1)
    assert resolved.intent.ranking == partial.ranking
    assert resolved.intent.ranking.limit == 3
    assert resolved.intent.ranking.include_cutoff_ties is True


def test_conflict_offers_only_original_choices():
    pending = start_clarification("Top products by units or revenue")
    assert isinstance(pending, PendingClarification)
    assert tuple(option.value for option in pending.question.options) == (
        Metric.UNITS_SOLD, Metric.PRODUCT_REVENUE,
    )
    retry = apply_reply(pending, _reply(pending, "product_order_count"))
    assert isinstance(retry, PendingClarification)
    assert retry.assessment == pending.assessment
    assert retry.feedback == "invalid_choice"


def test_stale_and_cross_conversation_replies_do_not_advance_state():
    first = start_clarification("Best-selling products")
    second = start_clarification("Best-selling products")
    assert isinstance(first, PendingClarification)
    assert isinstance(second, PendingClarification)
    assert first.question.id != second.question.id
    assert apply_reply(second, _reply(first, "units_sold")) is second

    invalid = _reply(first, "")
    retry = apply_reply(first, invalid)
    assert isinstance(retry, PendingClarification)
    assert retry.turn == 2
    assert retry.question.id != first.question.id
    assert retry.question.options == first.question.options
    assert apply_reply(retry, invalid) is retry
    assert apply_reply(retry, _reply(first, "units_sold")) is retry

    resolved = apply_reply(retry, _reply(retry, "units_sold"))
    assert isinstance(resolved, ClearIntent)
    assert apply_reply(resolved, _reply(retry, "product_revenue")) is resolved
    assert second.turn == 1 and second.assessment.intent.metric is None


@pytest.mark.parametrize("last_answer", ["units_sold", "both"])
def test_third_turn_resolves_or_stops(last_answer):
    state = start_clarification("Best-selling products last quarter")
    assert isinstance(state, PendingClarification)
    partial = state.assessment.intent
    for expected_turn in (2, 3):
        state = apply_reply(state, _reply(state, "both"))
        assert isinstance(state, PendingClarification)
        assert state.turn == expected_turn
        assert state.assessment.intent == partial

    final = apply_reply(state, _reply(state, last_answer))
    if last_answer == "units_sold":
        assert isinstance(final, ClearIntent)
        assert final.intent.metric is Metric.UNITS_SOLD
    else:
        assert isinstance(final, UnresolvedClarification)
        assert final.reason == "turn_limit"
        assert final.intent == partial
        assert apply_reply(final, _reply(state, "units_sold")) is final


def test_malformed_reply_fails_contract_validation():
    pending = start_clarification("Best-selling products")
    assert isinstance(pending, PendingClarification)
    with pytest.raises(ValidationError):
        _reply(pending, "a" * 201)


@pytest.mark.parametrize(("question", "steps", "metric", "dimension", "start", "limit"), [
    ("Show me the top customers", [("metric", "Total spending"), ("period", "Last year"),
                                   ("limit", "Top 10")], "customer_spend", "customer", "2025-01-01", 10),
    ("Top 7 customers by completed orders last quarter", [],
     "completed_orders", "customer", "2025-10-01", 7),
    ("Top customers by revenue last month", [("limit", "All customers")],
     "customer_spend", "customer", "2025-12-01", None),
    ("Rank the top 5 customers last month", [("metric", "completed_orders")],
     "completed_orders", "customer", "2025-12-01", 5),
    ("Top 12 customers by total spending", [("period", "All available history")],
     "customer_spend", "customer", "2024-01-01", 12),
    ("Show sales trends", [("metric", "Units sold"), ("period", "Last 30 days"),
                           ("grouping", "Daily")], "units_sold", "day", "2025-12-02", None),
    ("Revenue trends last year", [("grouping", "Weekly")], "revenue", "week", "2025-01-01", None),
    ("Weekly revenue trends last quarter", [], "revenue", "week", "2025-10-01", None),
    ("Monthly sales trends last year", [("metric", "Revenue")], "revenue", "month", "2025-01-01", None),
    ("Recent sales", [("metric", "Completed orders"), ("period", "Last month")],
     "completed_orders", None, "2025-12-01", None),
])
def test_only_missing_fields_are_requested(question, steps, metric, dimension, start, limit):
    state = start_clarification(question)
    seen = set()
    for field, answer in steps:
        assert isinstance(state, PendingClarification)
        assert state.assessment.ambiguity.field == field
        assert state.question.id not in seen
        seen.add(state.question.id)
        state = apply_reply(state, _reply(state, answer))
    assert isinstance(state, ClearIntent)
    assert state.intent.metric.value == metric
    assert state.intent.dimension == dimension
    assert state.intent.period.start.isoformat() == start
    if dimension == "customer":
        assert state.intent.ranking.limit == limit
        assert state.intent.ranking.direction == "descending"
    else:
        assert state.intent.ranking is None


def test_invalid_answers_are_counted_per_field_and_retain_scope():
    first = start_clarification("Top customers")
    assert isinstance(first, PendingClarification)
    retry = apply_reply(first, _reply(first, "Last year"))
    period = apply_reply(retry, _reply(retry, "customer_spend"))
    assert period.turn == 1 and period.feedback is None
    assert apply_reply(period, _reply(first, "completed_orders")) is period
    limit = apply_reply(period, _reply(period, "last_year"))
    for invalid in ("Last month", "Top 0", "all products"):
        limit = apply_reply(limit, _reply(limit, invalid))
    assert isinstance(limit, UnresolvedClarification)
    assert limit.intent.metric.value == "customer_spend"
    assert limit.intent.period.start == date(2025, 1, 1)
    assert limit.intent.ranking is None


@pytest.mark.parametrize("question", [
    "Top customers by profit", "Top 0 customers", "Recent sales last year",
    "Top customers in category Books", "Sales trends by city", "Top customers by orders and spending",
])
def test_unsupported_customer_or_trend_scope_stops(question):
    assert isinstance(start_clarification(question), UnsupportedIntent)


def test_customer_order_count_does_not_assume_completion_status():
    state = start_clarification("Top 8 customers by orders last quarter")
    assert isinstance(state, PendingClarification)
    assert [option.value for option in state.question.options] == ["orders_placed", "completed_orders"]
    retry = apply_reply(state, _reply(state, "Total spending"))
    assert retry.feedback == "invalid_choice"
    ready = apply_reply(retry, _reply(retry, "Orders placed"))
    assert isinstance(ready, ClearIntent)
    assert ready.intent.metric == Metric.ORDERS_PLACED
    assert ready.intent.ranking.limit == 8
    assert ready.intent.period.start == date(2025, 10, 1)


def test_explicit_grouping_skips_prompt_and_conflicting_groups_stop():
    ready = start_clarification("Revenue trends by month last year")
    assert isinstance(ready, ClearIntent)
    assert ready.intent.dimension == "month"
    assert isinstance(start_clarification("Weekly revenue trends by day last year"), UnsupportedIntent)
