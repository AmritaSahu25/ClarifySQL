"""Analyze a bounded set of FAQ forms against the Phase 2 business glossary."""
import re
from datetime import date, timedelta

from app.schemas.intent import (
    AmbiguousIntent, AnalyticalIntent, ClearIntent, DateRange, IntentAssessment,
    IntentFilters, Metric, MetricAmbiguity, Ranking, UnsupportedIntent,
)

_CUTOFF = date(2026, 1, 1)
_HISTORY = date(2024, 1, 1)
_PERIOD_STARTS = {
    "last month": date(2025, 12, 1),
    "last quarter": date(2025, 10, 1),
    "last year": date(2025, 1, 1),
}
_PERIOD = re.compile(r" (?:(?:for|in|over) (?:the )?)?(last month|last quarter|last year|last ([1-9][0-9]{0,2}) days)$", re.I)
_CATEGORY = re.compile(r' in (?:the )?category "([^"]{1,100})"$', re.I)
_PREFIX = re.compile(r"^(?:(?:show(?: me)?|list|count|what is) )", re.I)
_PRODUCT_RANKING = re.compile(
    r"(?:(?:best[- ]selling products)|(?:top(?: ([1-9][0-9]{0,5}))? products)"
    r"|(?:top ([1-9][0-9]{0,5}) product ranks))(?: by (.+))?"
)
_PRODUCT_METRICS = {
    "units": Metric.UNITS_SOLD,
    "units sold": Metric.UNITS_SOLD,
    "revenue": Metric.PRODUCT_REVENUE,
    "product revenue": Metric.PRODUCT_REVENUE,
    "orders": Metric.PRODUCT_ORDER_COUNT,
    "distinct orders": Metric.PRODUCT_ORDER_COUNT,
    "distinct completed orders": Metric.PRODUCT_ORDER_COUNT,
}
_PRODUCT_CHOICES = tuple(dict.fromkeys(_PRODUCT_METRICS.values()))
_SIMPLE_REQUESTS = {
    "registered customers": (Metric.REGISTERED_CUSTOMERS, None),
    "how many registered customers": (Metric.REGISTERED_CUSTOMERS, None),
    "revenue": (Metric.REVENUE, None),
    "total revenue": (Metric.REVENUE, None),
    "monthly revenue": (Metric.REVENUE, "month"),
    "revenue by month": (Metric.REVENUE, "month"),
    "orders placed": (Metric.ORDERS_PLACED, None),
    "completed orders": (Metric.COMPLETED_ORDERS, None),
}


def _split_scope(question: str) -> tuple[str, DateRange | None, IntentFilters]:
    """Extract the supported suffixes while retaining case in category values."""
    period = None
    category = None
    for _ in range(2):
        date_match = _PERIOD.search(question) if period is None else None
        category_match = _CATEGORY.search(question) if category is None else None
        if date_match:
            days = date_match[2]
            start = _CUTOFF - timedelta(days=int(days)) if days else _PERIOD_STARTS[date_match[1].lower()]
            period = DateRange(start=start, end=_CUTOFF)
            question = question[:date_match.start()]
        elif category_match and category_match[1].strip():
            category = category_match[1]
            question = question[:category_match.start()]
        else:
            break
    return question, period, IntentFilters(category=category)


def _assess_ranking(
    match: re.Match[str], period: DateRange, filters: IntentFilters,
) -> IntentAssessment:
    row_limit, rank_limit, requested_metric = match.groups()
    limit = row_limit or rank_limit
    ranking = Ranking(limit=int(limit) if limit else None, include_cutoff_ties=rank_limit is not None)
    choices = _PRODUCT_CHOICES
    if requested_metric:
        terms = requested_metric.split(" or ")
        if any(term not in _PRODUCT_METRICS for term in terms):
            return UnsupportedIntent(reason="outside_policy")
        choices = tuple(dict.fromkeys(_PRODUCT_METRICS[term] for term in terms))

    metric = choices[0] if len(choices) == 1 else None
    intent = AnalyticalIntent(metric=metric, dimension="product", period=period, filters=filters, ranking=ranking)
    if metric is not None:
        return ClearIntent(intent=intent)
    reason = "conflicting_metrics" if requested_metric else "missing_metric"
    return AmbiguousIntent(intent=intent, ambiguity=MetricAmbiguity(reason=reason, choices=choices))


def assess_intent(question: str) -> IntentAssessment:
    """Classify a supported request without contacting a provider or database."""
    if len(question) > 2000:
        return UnsupportedIntent(reason="outside_policy")

    text = question.strip().rstrip("?.").strip()
    text = re.sub(r"^(show(?: me)?|list|count|what is) the ", r"\1 ", text, flags=re.I)
    text = re.sub(r"\b(last month|last quarter|last year)[’\x27]s (revenue)$", r"\2 \1", text, flags=re.I)
    core, period, filters = _split_scope(text)
    core = _PREFIX.sub("", " ".join(core.lower().split()))
    if re.fullmatch(r"(?:total |net |gross )?(?:profit|margin|profit margin)", core):
        return UnsupportedIntent(reason="unavailable_data")

    sales_period = period or DateRange(start=_HISTORY, end=_CUTOFF)
    ranking = _PRODUCT_RANKING.fullmatch(core)
    if ranking:
        return _assess_ranking(ranking, sales_period, filters)

    if core in _SIMPLE_REQUESTS and filters.category is None:
        metric, dimension = _SIMPLE_REQUESTS[core]
        if metric is Metric.REGISTERED_CUSTOMERS and period is not None:
            return UnsupportedIntent(reason="outside_policy")
        return ClearIntent(intent=AnalyticalIntent(
            metric=metric, dimension=dimension,
            period=None if metric is Metric.REGISTERED_CUSTOMERS else sales_period,
        ))

    return UnsupportedIntent(reason="outside_policy")
