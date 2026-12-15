"""Paired offline benchmark. Run with python -m scripts.benchmark."""

import json
from collections import Counter
from datetime import date
from math import ceil
from statistics import median
from time import perf_counter_ns

from app.llm.models import GenerationRequest, GenerationResponse
from app.schemas.clarification import ClarificationReply, PendingClarification
from app.schemas.intent import AnalyticalIntent, ClearIntent, DateRange, IntentFilters, Metric, Ranking
from app.services.clarification import apply_reply, start_clarification
from app.services.prompt_builder import ASSISTED_PROMPT_VERSION, PROMPT_VERSION
from app.services.sql_generator import SQLGenerator
from app.services.sql_validation import SQLValidationError, validate_sql

# Each row specifies wording, intended metric, grouping, limit, ties and scripted reply.
STEMS = (
    ("Total revenue", "revenue", None, None, False, None),
    ("Revenue by month", "revenue", "month", None, False, None),
    ("Count orders placed", "orders_placed", None, None, False, None),
    ("Completed orders", "completed_orders", None, None, False, None),
    ("Top 5 products by units sold", "units_sold", "product", 5, False, None),
    ("Top 3 product ranks by revenue", "product_revenue", "product", 3, True, None),
    ("Best selling products by distinct orders", "product_order_count", "product", None, False, None),
    ('Top products by units in category "Home Audio"', "units_sold", "product", None, False, None),
    ("How many orders were completed", "completed_orders", None, None, False, None),
    ("Rank products by units sold", "units_sold", "product", None, False, None),
    ("Best-selling products", "units_sold", "product", None, False, "Units sold"),
    ("Top products", "product_revenue", "product", None, False, "product_revenue"),
    ("Top 10 products", "product_order_count", "product", 10, False, "Distinct completed orders"),
    ("Top 3 product ranks by units or revenue", "units_sold", "product", 3, True, "units_sold"),
    ("Top products by orders or revenue", "product_revenue", "product", None, False, "Product revenue"),
    ("Best selling products by units or orders", "product_order_count", "product", None, False, "product_order_count"),
    ('Top 4 products in category "Home Audio"', "product_revenue", "product", 4, False, "product_revenue"),
    ('Top 2 product ranks in category "Computers"', "units_sold", "product", 2, True, "units_sold"),
    ("Which products sold best", "product_order_count", "product", None, False, "product_order_count"),
    ("Rank the top 5 products", "product_revenue", "product", 5, False, "product_revenue"),
)
PERIODS = {
    "": date(2024, 1, 1),
    " last year": date(2025, 1, 1),
    " last quarter": date(2025, 10, 1),
    " last month": date(2025, 12, 1),
    " over the last 30 days": date(2025, 12, 2),
}


def cases(*, revised: bool = False):
    for stem, metric, group, limit, ties, reply in STEMS:
        if revised and '"Home Audio"' in stem:
            stem = stem.replace("Home Audio", "Books" if reply else "Electronics")
        category = stem.split('"')[1] if '"' in stem else None
        ranking = Ranking(limit=limit, include_cutoff_ties=ties) if group == "product" else None
        for suffix, start in PERIODS.items():
            expected = AnalyticalIntent(
                metric=Metric(metric), dimension=group, filters=IntentFilters(category=category),
                period=DateRange(start=start, end=date(2026, 1, 1)), ranking=ranking,
            )
            yield stem + suffix, expected, reply


class OfflineProbe:
    """Constant policy probe independent of the question and reference labels."""

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        return GenerationResponse(
            status="candidate", sql="SELECT COUNT(*) FROM public.orders",
            interpretation="Validation timing fixture", assumptions=[],
        )


def measure(generator: SQLGenerator, question: str, assisted: bool, reply: str | None) -> dict:
    start = perf_counter_ns()
    state = None
    asked = False
    if assisted:
        state = start_clarification(question)
        asked = isinstance(state, PendingClarification)
        if isinstance(state, PendingClarification) and reply:
            state = apply_reply(state, ClarificationReply(question_id=state.question.id, answer=reply))
        result = generator.generate_assisted(state)
    else:
        result = generator.generate(question)

    if assisted and not isinstance(state, ClearIntent):
        outcome = state.status
    else:
        try:
            validate_sql(result.response.sql)
            outcome = "accepted"
        except SQLValidationError as exc:
            outcome = "rejected:" + exc.reason.value
    elapsed = (perf_counter_ns() - start) / 1_000_000
    return dict(ms=elapsed, asked=asked, outcome=outcome,
                intent=state.intent if isinstance(state, ClearIntent) else None)


def summarize(rows: list[dict]) -> dict:
    positives = sum(row["ambiguous"] for row in rows)
    asked = sum(row["asked"] for row in rows)
    hits = sum(row["asked"] and row["ambiguous"] for row in rows)
    resolved = sum(row["asked"] and row["ambiguous"] and row["match"] for row in rows)

    def rate(count, total):
        return [count, total, round(count / total, 4) if total else None]

    return {
        "precision": rate(hits, asked), "recall": rate(hits, positives),
        "f1": rate(2 * hits, asked + positives),
        "resolution": rate(resolved, positives),
        "unnecessary": rate(asked - hits, len(rows) - positives),
        "intent_match": rate(sum(row["match"] for row in rows), len(rows)),
    }


def main(*, revised: bool = False) -> None:
    generator = SQLGenerator(OfflineProbe(), provider_name="fixture", model="count-v1")
    modes = ("baseline", "assisted")
    runs = {mode: [] for mode in modes}
    rows = []
    for mode in modes:
        measure(generator, "Orders placed", mode == "assisted", None)
    for index, (question, expected, reply) in enumerate(cases(revised=revised)):
        for mode in modes if index % 2 == 0 else reversed(modes):
            runs[mode].append(measure(generator, question, mode == "assisted", reply))
        assisted = runs["assisted"][-1]
        rows.append(dict(question=question, ambiguous=reply is not None, asked=assisted["asked"],
                         match=assisted["intent"] == expected, outcome=assisted["outcome"]))

    report = {"prompts": [PROMPT_VERSION, ASSISTED_PROMPT_VERSION], "clarification": summarize(rows),
              "misses": [row for row in rows if not row["match"] or row["asked"] != row["ambiguous"]]}
    for mode, samples in runs.items():
        times = sorted(sample["ms"] for sample in samples)
        outcomes = Counter(sample["outcome"] for sample in samples)
        rejected = sum(count for name, count in outcomes.items() if name.startswith("rejected:"))
        report[mode] = dict(assigned=len(times), outcomes=outcomes, execution_accuracy=None,
                            rejection_counts=[rejected, rejected + outcomes["accepted"]],
                            median_ms=round(median(times), 3),
                            p95_ms=round(times[ceil(len(times) * .95) - 1], 3))
    if revised:
        report["benchmark"] = "v2"
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--revised", action="store_true")
    main(revised=parser.parse_args().revised)
