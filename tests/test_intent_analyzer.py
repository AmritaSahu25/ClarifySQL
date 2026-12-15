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


@pytest.mark.parametrize(("question", "metric", "group"), [
    ("How many orders were completed last month?", "completed_orders", None),
    ("How many orders did we place last month?", "orders_placed", None),
    ("What was the average order value last month?", "average_order_value", None),
    ("Show me AOV last month", "average_order_value", None),
    ("Break down revenue by category last month", "category_revenue", "category"),
    ("Please show me revenue by category last month", "category_revenue", "category"),
    ("What was our monthly revenue last month?", "revenue", "month"),
    ("How many repeat customers did we have last month?", "repeat_customers", None),
    ("Count cancelled orders last month", "cancelled_orders", None),
    ("Rank products by quantity sold last month", "units_sold", "product"),
    ("Which products sold the most units last month?", "units_sold", "product"),
    ("Which products generated the most revenue last month?", "product_revenue", "product"),
])
def test_glossary_phrasings(question, metric, group):
    state = assess_intent(question)
    assert isinstance(state, ClearIntent)
    assert state.intent.metric.value == metric
    assert state.intent.dimension == group
    assert state.intent.period.start == date(2025, 12, 1)


@pytest.mark.parametrize(("question", "limit", "ties"), [
    ("What were our best sellers last quarter in category Electronics?", None, False),
    ("Which items performed best last quarter in category Electronics?", None, False),
    ("Which products sold best in category electronics last quarter?", None, False),
    ("Rank the top 7 products last quarter in the category Electronics", 7, False),
    ("List the top 2 product ranks in category ELECTRONICS last quarter", 2, True),
    ("What were the best-selling products last quarter in category Electronics?", None, False),
])
def test_ranking_paraphrases_retain_scope(question, limit, ties):
    state = assess_intent(question)
    assert isinstance(state, AmbiguousIntent)
    assert state.intent.ranking.limit == limit
    assert state.intent.ranking.include_cutoff_ties is ties
    assert state.intent.filters.category == "Electronics"
    assert state.intent.period.start == date(2025, 10, 1)


def test_unquoted_category_keeps_conjunction_and_catalog_case():
    state = assess_intent("Rank products by revenue in category home and kitchen")
    assert isinstance(state, ClearIntent)
    assert state.intent.filters.category == "Home and kitchen"


@pytest.mark.parametrize("question", [
    "Top products in category Electronics or Books",
    "Top products in category Computers under 500",
    "Top products in category Books last month last year",
    "Rank products by profit and revenue",
    "Rank products by units sold and revenue",
    "How many orders were completed in Mumbai?",
    "Rank the top 0 products",
    "Top products last 999 days",
    "How much did we earn last month?",
    "Count top products",
    "Revenue by category and month",
    "Top customers by revenue in Mumbai",
])
def test_unsupported_scope_is_never_silently_dropped(question):
    assert isinstance(assess_intent(question), UnsupportedIntent)
