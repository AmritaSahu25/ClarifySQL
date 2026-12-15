"""Cross-check every benchmark answer from line items and successful captures."""
from collections import Counter, defaultdict
from datetime import datetime, time

import pytest

from app.services.sql_executor import QueryResult
from scripts.benchmark import cases
from scripts.execution_scoring import answer_key, compare
from scripts.generate_data import IST, generate


def period_reports(data, period):
    start = datetime.combine(period.start, time.min, IST)
    end = datetime.combine(period.end, time.min, IST)
    orders = data["orders"]
    placed = sum(start <= row[1] < end for row in orders)
    captures = {}
    for oid, _, _, status, amount, _ in data["payments"]:
        order = orders[oid - 1]
        if status == "successful" and order[2] == "completed" and start <= order[4] < end:
            assert amount == order[3] and oid not in captures
            captures[oid] = amount

    monthly = Counter()
    units, revenue, baskets = Counter(), Counter(), defaultdict(set)
    for oid, pid, qty, price in data["order_items"]:
        if oid in captures:
            month = orders[oid - 1][4].astimezone(IST).date().replace(day=1)
            monthly[month] += qty * price
            units[pid] += qty
            revenue[pid] += qty * price
            baskets[pid].add(oid)
    assert sum(monthly.values()) == sum(captures.values())
    return {
        "orders_placed": ((placed,),), "completed_orders": ((len(captures),),),
        "revenue": ((sum(captures.values()),),), "month": tuple(sorted(monthly.items())),
        "units_sold": units, "product_revenue": revenue,
        "product_order_count": {p: len(ids) for p, ids in baskets.items()},
    }


def product_rows(data, values, scope):
    rows = []
    for pid, product in enumerate(data["products"], 1):
        category = data["categories"][product[0] - 1][0]
        if pid in values and scope.filters.category in (None, category):
            rows.append((pid, product[1], values[pid]))
    rows.sort(key=lambda row: row[2], reverse=True)  # stable ID order
    limit = scope.ranking.limit
    if limit and scope.ranking.include_cutoff_ties:
        rank = 0
        previous = None
        for i, row in enumerate(rows):
            if row[2] != previous:
                rank += 1
                previous = row[2]
            if rank > limit:
                return tuple(rows[:i])
        return tuple(rows)
    return tuple(rows[:limit])


@pytest.mark.parametrize("revised", [False, True])
def test_independent_answers(revised):
    data = generate()
    key = answer_key(revised=revised)
    reports = {}
    replay = {}
    for question, scope, _ in cases(revised=revised):
        if scope.period.start not in reports:
            reports[scope.period.start] = period_reports(data, scope.period)
        period = reports[scope.period.start]
        if scope.dimension == "product":
            rows = product_rows(data, period[scope.metric], scope)
            width = 3
        else:
            rows = period[scope.dimension or scope.metric]
            width = 2 if scope.dimension else 1
        assert key[question].rows == rows, question
        replay[question] = QueryResult(("value",) * width, rows, False)
    assert len(key) == len(replay) == 100
    summary = compare(key, replay, replay, revised=revised)
    assert summary["baseline"]["counts"] == {"correct": 100}
    if revised:
        assert summary["above_row_limit"] == 0
        assert all(a.rows for a in key.values())
        assert len(key.keys() - {q for q, _, _ in cases()}) == 10
        long = next(q for q, a in key.items() if len(a.rows) > 100)
        result = replay[long]
        replay[long] = QueryResult(result.columns, result.rows[:100], True)
        assert compare(key, replay, {}, revised=True)["baseline"]["counts"]["truncated"] == 1
