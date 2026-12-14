"""Labeled offline examples for the first Phase 4 review."""
from datetime import date

import pytest

from app.schemas.intent import AmbiguousIntent, ClearIntent, Metric, UnsupportedIntent
from app.services.intent_analyzer import assess_intent


@pytest.mark.parametrize(("question", "metric", "dimension", "start"), [
    ("How many registered customers?", Metric.REGISTERED_CUSTOMERS, None, None),
    ("Show last month's revenue", Metric.REVENUE, None, date(2025, 12, 1)),
    ("What is total revenue?", Metric.REVENUE, None, date(2024, 1, 1)),
    ("Show revenue by month last year", Metric.REVENUE, "month", date(2025, 1, 1)),
    ("Count orders placed over the last 30 days", Metric.ORDERS_PLACED, None, date(2025, 12, 2)),
    ("Count completed orders last quarter", Metric.COMPLETED_ORDERS, None, date(2025, 10, 1)),
    ("Top 5 products by distinct orders", Metric.PRODUCT_ORDER_COUNT, "product", date(2024, 1, 1)),
])
def test_clear_questions(question, metric, dimension, start):
    result = assess_intent(question)
    assert isinstance(result, ClearIntent)
    assert result.intent.metric is metric
    assert result.intent.dimension == dimension
    if start:
        assert result.intent.period.start == start
        assert result.intent.period.end == date(2026, 1, 1)
        assert result.intent.period.timezone == "Asia/Kolkata"
    else:
        assert result.intent.period is None


@pytest.mark.parametrize("question", [
    'Show the best-selling products last month in category "Home Audio".',
    'List best selling products in category "Home Audio" last month',
])
def test_missing_ranking_metric_preserves_scope(question):
    result = assess_intent(question)
    assert isinstance(result, AmbiguousIntent)
    assert result.ambiguity.reason == "missing_metric"
    assert result.ambiguity.choices == (Metric.UNITS_SOLD, Metric.PRODUCT_REVENUE, Metric.PRODUCT_ORDER_COUNT)
    assert result.intent.metric is None
    assert result.intent.dimension == "product"
    assert result.intent.filters.category == "Home Audio"
    assert result.intent.period.start == date(2025, 12, 1)


def test_conflicting_metrics_preserve_rank_limit_and_ties():
    result = assess_intent("Top 3 product ranks by units or revenue")
    assert isinstance(result, AmbiguousIntent)
    assert result.ambiguity.reason == "conflicting_metrics"
    assert result.ambiguity.choices == (Metric.UNITS_SOLD, Metric.PRODUCT_REVENUE)
    assert result.intent.ranking.limit == 3
    assert result.intent.ranking.include_cutoff_ties


def test_exact_row_limit_excludes_cutoff_ties():
    result = assess_intent("Top 3 products by revenue")
    assert isinstance(result, ClearIntent)
    assert result.intent.ranking.limit == 3
    assert result.intent.ranking.include_cutoff_ties is False


@pytest.mark.parametrize(("question", "reason"), [
    ("Show total profit last month", "unavailable_data"),
    ("Revenue for wholesale customers", "outside_policy"),
    ("Registered customers last month", "outside_policy"),
    ("Best selling products by weight", "outside_policy"),
    ("Best selling products by units and revenue", "outside_policy"),
    ('Revenue in category "Home Audio"', "outside_policy"),
    ("Revenue last month last year", "outside_policy"),
    (" ", "outside_policy"),
])
def test_unsupported_requests(question, reason):
    result = assess_intent(question)
    assert isinstance(result, UnsupportedIntent)
    assert result.reason == reason
