"""Analyze a bounded set of FAQ forms against the Phase 2 business glossary."""
import re
from datetime import date, timedelta

from app.db.catalog import CATALOG
from app.schemas.intent import (
    AmbiguousIntent, AnalyticalIntent, ClearIntent, DateRange, IntentAssessment,
    IntentFilters, Metric, MetricAmbiguity, Ranking, ScopeAmbiguity, UnsupportedIntent,
)

_CUTOFF = date(2026, 1, 1)
_HISTORY = date(2024, 1, 1)
_PERIOD_STARTS = {
    "last month": date(2025, 12, 1),
    "last quarter": date(2025, 10, 1),
    "last year": date(2025, 1, 1),
}
REPORTING_PERIODS = {
    name.replace(" ", "_"): DateRange(start=start, end=_CUTOFF)
    for name, start in _PERIOD_STARTS.items()
}
REPORTING_PERIODS["last_30_days"] = DateRange(start=_CUTOFF - timedelta(days=30), end=_CUTOFF)
REPORTING_PERIODS["all_history"] = DateRange(start=_HISTORY, end=_CUTOFF)
_CUSTOMER_RANKING = re.compile(
    r"(?:rank (?:the )?)?top(?: ([1-9][0-9]{0,5}))? customers(?: by (.+))?"
)
_CUSTOMER_METRICS = {
    "total spending": Metric.CUSTOMER_SPEND,
    "spending": Metric.CUSTOMER_SPEND,
    "spend": Metric.CUSTOMER_SPEND,
    "revenue": Metric.CUSTOMER_SPEND,
    "completed orders": Metric.COMPLETED_ORDERS,
    "number of completed orders": Metric.COMPLETED_ORDERS,
    "orders placed": Metric.ORDERS_PLACED,
}
_TREND = re.compile(
    r"(?:(daily|weekly|monthly) )?(sales|revenue|units sold|completed orders) trends?"
    r"(?: by (day|week|month))?"
)
_TREND_METRICS = {
    "revenue": Metric.REVENUE,
    "units sold": Metric.UNITS_SOLD,
    "completed orders": Metric.COMPLETED_ORDERS,
}
_GROUPS = {"daily": "day", "weekly": "week", "monthly": "month"}
_PERIOD = re.compile(r" (?:(?:for|in|over) (?:the )?)?(last month|last quarter|last year|last ([1-9][0-9]{0,2}) days)$", re.I)
# Bare names must match the complete catalog label. Otherwise trailing
# conditions could be swallowed as part of a category. Keep the historical
# empty-result category from the benchmark available as well.
_CATEGORY_NAMES = {name.casefold(): name for name, _, _ in CATALOG}
_CATEGORY_NAMES["home audio"] = "Home Audio"
_CATEGORY = re.compile(r' in (?:the )?category (?:"([^"]{1,100})"|([^"]{1,100}))$', re.I)
_PREFIX = re.compile(r"^(?:please )?(?:show(?: me)?|list|what (?:is|was|are|were)) (?:the |our )?")
_PRODUCT_RANKING = re.compile(
    r"(?:best[- ]selling products|best sellers|which (?:products|items) (?:sold|performed) best"
    r"|rank (?:the )?products"
    r"|(?:rank (?:the )?)?top(?: ([1-9][0-9]{0,5}))? products"
    r"|(?:rank (?:the )?)?top ([1-9][0-9]{0,5}) product ranks)(?: by (.+))?"
)
_RANKING_ALIASES = {
    "which products sold the most units": "top products by units",
    "which products generated the most revenue": "top products by revenue",
    "which products had the most orders": "top products by orders",
}
_PRODUCT_METRICS = {
    "quantity sold": Metric.UNITS_SOLD,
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
    "revenue": (Metric.REVENUE, None),
    "total revenue": (Metric.REVENUE, None),
    "monthly revenue": (Metric.REVENUE, "month"),
    "revenue by month": (Metric.REVENUE, "month"),
    "orders placed": (Metric.ORDERS_PLACED, None),
    "completed orders": (Metric.COMPLETED_ORDERS, None),
    "orders completed": (Metric.COMPLETED_ORDERS, None),
    "placed orders": (Metric.ORDERS_PLACED, None),
    "cancelled orders": (Metric.CANCELLED_ORDERS, None),
    "orders cancelled": (Metric.CANCELLED_ORDERS, None),
    "repeat customers": (Metric.REPEAT_CUSTOMERS, None),
    "average order value": (Metric.AVERAGE_ORDER_VALUE, None),
    "aov": (Metric.AVERAGE_ORDER_VALUE, None),
    "revenue by category": (Metric.CATEGORY_REVENUE, "category"),
    "category revenue": (Metric.CATEGORY_REVENUE, "category"),
    "break down revenue by category": (Metric.CATEGORY_REVENUE, "category"),
    "break down revenue by month": (Metric.REVENUE, "month"),
}
_COUNT_REQUESTS = {
    "registered customers", "completed orders", "orders completed", "orders placed",
    "placed orders", "cancelled orders", "orders cancelled", "repeat customers",
}
_ORDER_VERBS = {
    "place": "orders placed", "complete": "completed orders", "cancel": "cancelled orders",
}


def _normalize_request(core: str) -> str:
    """Normalize only complete count questions and ranking paraphrases."""
    core = _PREFIX.sub("", core)
    active = re.fullmatch(r"how many orders did we (place|complete|cancel)", core)
    if active:
        return _ORDER_VERBS[active[1]]
    passive = re.fullmatch(r"how many orders were (placed|completed|cancelled)", core)
    if passive:
        return "orders " + passive[1]
    count = re.fullmatch(r"(?:count|number of|how many) (?:the )?(.+?)(?: did we have)?", core)
    if count and count[1] in _COUNT_REQUESTS:
        return count[1]
    return _RANKING_ALIASES.get(core, core)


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
        elif category_match:
            quoted, bare = category_match.groups()
            category = quoted.strip() if quoted else _CATEGORY_NAMES.get(bare.casefold())
            if not category:
                break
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


def _plan(
    intent: AnalyticalIntent, choices: tuple[Metric, ...], *, trend: bool = False,
) -> IntentAssessment:
    """Ask only for absent fields, in a stable order, with no implicit ranking cap."""
    missing = []
    if intent.period is None:
        missing.append(ScopeAmbiguity(field="period"))
    if trend and intent.dimension is None:
        missing.append(ScopeAmbiguity(field="grouping"))
    if intent.dimension == "customer" and intent.ranking is None:
        missing.append(ScopeAmbiguity(field="limit"))
    if intent.metric is None:
        return AmbiguousIntent(
            intent=intent, ambiguity=MetricAmbiguity(reason="missing_metric", choices=choices),
            remaining=tuple(missing),
        )
    if missing:
        return AmbiguousIntent(intent=intent, ambiguity=missing[0], remaining=tuple(missing[1:]))
    return ClearIntent(intent=intent)


def _assess_customer(match: re.Match[str], period: DateRange | None) -> IntentAssessment:
    limit, term = match.groups()
    choices = (Metric.CUSTOMER_SPEND, Metric.COMPLETED_ORDERS)
    if term in ("orders", "number of orders"):
        choices = (Metric.ORDERS_PLACED, Metric.COMPLETED_ORDERS)
    elif term and term not in _CUSTOMER_METRICS:
        return UnsupportedIntent(reason="outside_policy")
    intent = AnalyticalIntent(
        dimension="customer", metric=_CUSTOMER_METRICS.get(term), period=period,
        ranking=Ranking(limit=int(limit)) if limit else None,
    )
    return _plan(intent, choices)


def assess_intent(question: str) -> IntentAssessment:
    """Classify a supported request without contacting a provider or database."""
    if len(question) > 2000:
        return UnsupportedIntent(reason="outside_policy")

    text = question.strip().rstrip("?.").strip()
    text = re.sub(r"\b(last month|last quarter|last year)[’\x27]s (revenue)$", r"\2 \1", text, flags=re.I)
    core, period, filters = _split_scope(text)
    if period and period.start < _HISTORY:
        return UnsupportedIntent(reason="outside_policy")
    core = _normalize_request(" ".join(core.lower().split()))
    if re.fullmatch(r"(?:total |net |gross )?(?:profit|margin|profit margin)", core):
        return UnsupportedIntent(reason="unavailable_data")

    if filters.category is None:
        customer = _CUSTOMER_RANKING.fullmatch(core)
        if customer:
            return _assess_customer(customer, period)
        trend = _TREND.fullmatch(core)
        if trend:
            grouping, measure, suffix = trend.groups()
            if grouping and suffix and _GROUPS[grouping] != suffix:
                return UnsupportedIntent(reason="outside_policy")
            intent = AnalyticalIntent(
                metric=_TREND_METRICS.get(measure), dimension=suffix or _GROUPS.get(grouping), period=period,
            )
            return _plan(intent, tuple(_TREND_METRICS.values()), trend=True)
        if core in ("recent sales", "recent revenue") and period is None:
            metric = Metric.REVENUE if core == "recent revenue" else None
            return _plan(AnalyticalIntent(metric=metric), tuple(_TREND_METRICS.values()))

    sales_period = period or REPORTING_PERIODS["all_history"]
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
