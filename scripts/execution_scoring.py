"""Offline answer construction and paired scoring. No provider or database calls."""
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
import argparse
import json

from app.schemas.intent import AnalyticalIntent
from app.services.sql_executor import BENCHMARK_ROWS, MAX_RESULT_ROWS, QueryResult
from scripts.benchmark import cases
from scripts.generate_data import Dataset, IST, fingerprint, generate
from scripts.seed_db import SNAPSHOT


@dataclass(frozen=True)
class Answer:
    width: int
    rows: tuple[tuple, ...]


class Failure(StrEnum):
    REJECTED = "rejected"
    UNRESOLVED = "unresolved"
    UNSUPPORTED = "unsupported"
    PROVIDER = "provider_error"
    EXECUTION = "execution_error"
    TIMEOUT = "timeout"
    OVERSIZE = "result_too_large"


def ranked_rows(values: dict, products: dict, limit: int | None, ties: bool) -> Answer:
    ids = sorted(values, key=lambda pid: (-values[pid], pid))
    if limit is not None:
        if ties:
            levels = set(sorted(set(values.values()), reverse=True)[:limit])
            ids = [pid for pid in ids if values[pid] in levels]
        else:
            ids = ids[:limit]
    return Answer(3, tuple((pid, products[pid][1], values[pid]) for pid in ids))


def expected(data: Dataset, intent: AnalyticalIntent) -> Answer:
    """Use one-based logical IDs from a fresh snapshot."""
    def in_period(timestamp):
        return intent.period.start <= timestamp.astimezone(IST).date() < intent.period.end

    metric = intent.metric
    if metric == "orders_placed":
        count = sum(in_period(row[1]) for row in data["orders"])
        return Answer(1, ((count,),))
    paid = {(oid, amount) for oid, _, _, status, amount, _ in data["payments"] if status == "successful"}
    sales = {}
    for oid, (_, _, status, total, finished, _) in enumerate(data["orders"], 1):
        if status == "completed" and finished and in_period(finished) and (oid, total) in paid:
            sales[oid] = (finished.astimezone(IST).date().replace(day=1), total)
    if metric == "completed_orders":
        return Answer(1, ((len(sales),),))
    if metric == "revenue":
        monthly = Counter()
        for month, amount in sales.values():
            monthly[month] += amount
        if intent.dimension == "month":
            return Answer(2, tuple(sorted(monthly.items())))
        return Answer(1, ((sum(monthly.values()),),))

    if metric not in {"product_order_count", "units_sold", "product_revenue"} or not intent.ranking:
        raise ValueError("Unsupported benchmark scope")
    products = dict(enumerate(data["products"], 1))
    category = intent.filters.category
    values = Counter()
    seen = set()
    for oid, pid, quantity, price in data["order_items"]:
        if oid not in sales or (category and data["categories"][products[pid][0] - 1][0] != category):
            continue
        if metric == "product_order_count":
            if (oid, pid) in seen:
                continue
            seen.add((oid, pid))
            values[pid] += 1
        else:
            values[pid] += quantity if metric == "units_sold" else quantity * price
    return ranked_rows(values, products, intent.ranking.limit, intent.ranking.include_cutoff_ties)


def answer_key(*, revised: bool = False) -> dict[str, Answer]:
    data = generate()
    if fingerprint(data) != SNAPSHOT:
        raise ValueError("Snapshot mismatch")
    return {question: expected(data, scope) for question, scope, _ in cases(revised=revised)}


def diagnose(answer: Answer, result: QueryResult | Failure) -> str:
    """Report the first mismatch without retaining SQL, column names or row values."""
    if isinstance(result, Failure):
        return result.value
    if result.truncated:
        return "truncated"
    if len(result.columns) != answer.width:
        return "column_count"
    if len(result.rows) != len(answer.rows):
        return "row_count"
    if any(isinstance(value, bool) for row in result.rows for value in row):
        return "value"
    if result.rows != answer.rows:
        return "ordering" if Counter(result.rows) == Counter(answer.rows) else "value"
    return "correct"


def outcome(answer: Answer, result: QueryResult | Failure) -> str:
    detail = diagnose(answer, result)
    return "incorrect" if detail in {"column_count", "row_count", "ordering", "value"} else detail


def compare(key: dict[str, Answer], baseline: dict, assisted: dict, *, revised: bool = False) -> dict:
    """Include every assignment, even when one mode never returned a result."""
    if not key or (baseline.keys() | assisted.keys()) - key.keys():
        raise ValueError("Invalid benchmark assignments")
    limit = BENCHMARK_ROWS if revised else MAX_RESULT_ROWS
    fits = {q for q, answer in key.items() if len(answer.rows) <= limit}
    report = {"above_row_limit": len(key) - len(fits), "within_row_limit": len(fits)}
    correct = []
    for name, results in (("baseline", baseline), ("assisted", assisted)):
        scores = {q: outcome(a, results[q]) if q in results else "missing" for q, a in key.items()}
        counts = Counter(scores.values())
        mismatches = Counter(diagnose(key[q], results[q]) for q in results if scores[q] == "incorrect")
        report[name] = dict(assigned=len(key), counts=dict(counts), mismatches=dict(mismatches),
                            accuracy=counts["correct"] / len(key))
        matched = {q for q, score in scores.items() if score == "correct"}
        report[name]["within_limit_accuracy"] = len(matched & fits) / len(fits) if fits else None
        correct.append(matched)
    report["gained"] = len(correct[1] - correct[0])
    report["lost"] = len(correct[0] - correct[1])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--revised", action="store_true")
    revised = parser.parse_args().revised
    key = answer_key(revised=revised)
    limit = BENCHMARK_ROWS if revised else MAX_RESULT_ROWS
    print(json.dumps({"assignments": len(key), "empty": sum(not a.rows for a in key.values()),
                      "above_row_limit": sum(len(a.rows) > limit for a in key.values()),
                      "execution_accuracy": None}))
