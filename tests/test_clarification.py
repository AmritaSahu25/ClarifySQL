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
