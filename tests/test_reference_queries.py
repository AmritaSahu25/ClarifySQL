"""Fixed reviewed report fixtures only. No application query execution endpoint."""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import os

import psycopg
import pytest

from app.llm.models import GenerationResponse
from app.schemas.sql_generation import GenerationMetadata, SQLGenerationResult
from app.services import sql_executor
from app.services.prompt_builder import ASSISTED_PROMPT_VERSION, PROMPT_VERSION
from app.services.schema_context import SCHEMA_VERSION
from scripts.generate_data import IST, generate
from scripts.init_db import ROOT
from scripts.seed_db import check_target, verify

DIRECTORY = ROOT / "database/reference_queries"
FILES = (
    "q01_customers_by_city.sql",
    "q02_expensive_products.sql",
    "q03_price_range.sql",
    "q04_customer_count.sql",
    "q05_order_statuses.sql",
    "q06_revenue.sql",
    "q07_average_order_value.sql",
    "q08_last_month.sql",
    "q09_monthly_revenue.sql",
    "q10_no_orders.sql",
    "q11_repeat_customers.sql",
    "q12_customer_ranking.sql",
    "q13_product_units.sql",
    "q14_product_revenue.sql",
    "q15_product_orders.sql",
    "q16_unsold_products.sql",
    "q17_category_revenue.sql",
    "q18_above_average.sql",
    "q19_successful_retries.sql",
    "q20_purchase_frequency.sql",
)


def query(number: int) -> str:
    return (DIRECTORY / FILES[number - 1]).read_text(encoding="utf-8")


def test_catalogue():
    assert sorted(p.name for p in DIRECTORY.glob("*.sql")) == list(FILES)
    for n in range(1, 21):
        assert FILES[n-1].startswith(f"q{n:02}_")
        assert query(n).count(";") == 1


def expected(keys: dict) -> dict:
    """Compute answers from generated rows, independent of the database calculations."""
    data = generate()
    customers = dict(zip(keys["customers"], data["customers"], strict=True))
    products = dict(zip(keys["products"], data["products"], strict=True))
    orders = dict(zip(keys["orders"], data["orders"], strict=True))
    categories = dict(zip(keys["categories"], data["categories"], strict=True))
    placed = {keys["customers"][row[0]-1] for row in orders.values()}
    completed = {oid: order for oid, order in orders.items() if order[2] == "completed"}
    monthly, visits, spend = Counter(), Counter(), Counter()
    units, revenue, category_sales = Counter(), Counter(), Counter()
    baskets = defaultdict(set)
    history = defaultdict(list)
    for order, _, _, status, amount, when in data["payments"]:
        oid = keys["orders"][order-1]
        history[oid].append((when, status))
        if status == "successful" and oid in completed:
            buyer, _, _, _, finished, _ = completed[oid]
            cid = keys["customers"][buyer-1]
            monthly[finished.astimezone(IST).date().replace(day=1)] += amount
            visits[cid] += 1
            spend[cid] += amount
    for order, product, quantity, price in data["order_items"]:
        oid = keys["orders"][order-1]
        if oid in completed:
            pid = keys["products"][product-1]
            units[pid] += quantity
            revenue[pid] += price * quantity
            baskets[pid].add(oid)
            category_sales[keys["categories"][products[pid][0]-1]] += price * quantity

    def ranked(values):
        return sorted(values, key=lambda k: (-values[k], k))

    def product_report(values):
        return [(p, products[p][1], values[p]) for p in ranked(values)]

    total = sum(revenue.values())
    average = total / len(completed)
    prices = [(p, row[1], row[3]) for p, row in products.items()]
    ranks = {v: i for i, v in enumerate(sorted(set(spend.values()), reverse=True), 1)}
    retries = []
    for oid, events in sorted(history.items()):
        states = [s for _, s in sorted(events, key=lambda x: x[0])]
        if "successful" in states and "failed" in states[:states.index("successful")]:
            retries.append((oid,))
    return {
        1: [(c, row[0]) for c, row in customers.items() if row[2] == "Mumbai"],
        2: sorted(prices, key=lambda row: (-row[2], row[0]))[:10],
        3: sorted((r for r in prices if 500 <= r[2] <= 2000), key=lambda r: (r[2], r[0])),
        4: [(len(customers),)],
        5: sorted(Counter(row[2] for row in orders.values()).items()),
        6: [(total,)],
        7: [(average.quantize(Decimal(".01"), rounding=ROUND_HALF_UP),)],
        8: [(monthly[date(2025, 12, 1)],)],
        9: sorted(monthly.items()),
        10: [(c, row[0]) for c, row in customers.items() if c not in placed],
        11: [(c, customers[c][0], visits[c]) for c in ranked(visits) if visits[c] >= 2],
        12: [(c, customers[c][0], spend[c], ranks[spend[c]]) for c in ranked(spend)[:10]],
        13: product_report(units),
        14: product_report(revenue),
        15: product_report({p: len(ids) for p, ids in baskets.items()}),
        16: [(p, row[1]) for p, row in products.items() if p not in units],
        17: [(c, categories[c][0], category_sales[c]) for c in ranked(category_sales)],
        18: sorted([(o, row[3]) for o, row in completed.items() if row[3] > average],
                   key=lambda r: (-r[1], r[0])),
        19: retries,
        20: [(round(Decimal(len(completed)) / len(visits), 4),)],
    }


@pytest.fixture(scope="module")
def reports():
    if os.getenv("CLARIFYSQL_REFERENCE_CASE") not in ("empty", "worked", "snapshot"):
        pytest.skip("Requires the isolated reference query test stage")
    with isolated_reader() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        db.execute("SET LOCAL statement_timeout = '5s'")
        db.execute("SET LOCAL TIME ZONE 'UTC'")
        check_target(db, "clarifysql_test", reading=True)
        yield db


def isolated_reader():
    return psycopg.connect(
        host="127.0.0.1", port=int(os.environ["CLARIFYSQL_TEST_PORT"]),
        user="clarifysql_app", dbname="clarifysql_test", connect_timeout=5,
        password=os.environ["CLARIFYSQL_TEST_APP_PASSWORD"],
    )


@pytest.mark.parametrize("number", range(1, 21), ids=FILES)
def test_restricted_report(number, answers, monkeypatch):
    monkeypatch.setattr(sql_executor, "get_connection", isolated_reader)
    result = sql_executor.execute_reviewed_query(query(number))
    expected_rows = answers.get(number, [])
    assert result.rows == tuple(expected_rows[:100])
    assert result.truncated == (len(expected_rows) > 100)


@pytest.mark.parametrize(("benchmark", "limit"), [(False, 100), (True, 200)])
@pytest.mark.parametrize("version", [PROMPT_VERSION, ASSISTED_PROMPT_VERSION])
@pytest.mark.parametrize("number", range(1, 21), ids=FILES)
def test_evaluator_with_reviewed_sql(number, version, answers, benchmark, limit):
    """Exercise both metadata variants with the same fixed SQL, without a model."""
    fixture = SQLGenerationResult(
        response=GenerationResponse(
            status="candidate", sql=query(number), interpretation=FILES[number - 1], assumptions=[],
        ),
        metadata=GenerationMetadata(
            provider="fixture", model="reviewed", schema_version=SCHEMA_VERSION, prompt_version=version,
        ),
    )
    result = sql_executor.evaluate_candidate(
        fixture, port=int(os.environ["CLARIFYSQL_TEST_PORT"]),
        password=os.environ["CLARIFYSQL_TEST_APP_PASSWORD"], benchmark=benchmark,
    )
    expected_rows = answers.get(number, [])
    if os.environ["CLARIFYSQL_REFERENCE_CASE"] == "snapshot":
        if number == 11:
            assert len(expected_rows) == 438
        if number in (13, 14, 15):
            assert len(expected_rows) == 180
    assert result is not None
    assert result.rows == tuple(expected_rows[:limit])
    assert result.truncated == (len(expected_rows) > limit)


def test_restricted_byte_budget(reports, monkeypatch):
    monkeypatch.setattr(sql_executor, "get_connection", isolated_reader)
    monkeypatch.setattr(sql_executor, "MAX_RESULT_BYTES", 2)
    with pytest.raises(sql_executor.SQLExecutionError, match="^result_too_large$"):
        sql_executor.execute_reviewed_query(query(4))


@pytest.fixture(scope="module")
def answers(reports):
    case = os.environ["CLARIFYSQL_REFERENCE_CASE"]
    if case == "empty":
        return {4: [(0,)], 6: [(0,)], 7: [(None,)], 8: [(0,)], 20: [(None,)]}
    if case == "worked":
        return WORKED
    verify(reports)
    # Physical IDs can have gaps after a rolled-back seed attempt.
    keys = {}
    for table, key in (("customers", "customer_id"), ("categories", "category_id"),
                       ("products", "product_id"), ("orders", "order_id")):
        keys[table] = [r[0] for r in reports.execute(f"SELECT {key} FROM public.{table} ORDER BY 1")]
    return expected(keys)


@pytest.mark.parametrize("number", range(1, 21), ids=FILES)
def test_reference_query(number, reports, answers):
    assert reports.execute(query(number)).fetchall() == answers.get(number, [])


# Hand-calculated results for tests/reference_case.sql, independent of the generator.
WORKED = {
    1: [(1, "A")],
    2: [(1, "Keyboard", 2000), (2, "Mouse", 500), (3, "Stand", 499)],
    3: [(2, "Mouse", 500), (1, "Keyboard", 2000)],
    4: [(4,)],
    5: [("cancelled", 1), ("completed", 3), ("processing", 1)],
    6: [(12000,)], 7: [(4000,)], 8: [(6000,)],
    9: [(date(2025, 12, 1), 6000), (date(2026, 1, 1), 6000)],
    10: [(4, "D")], 11: [(1, "A", 2)],
    12: [(1, "A", 6000, 1), (2, "B", 6000, 1)],
    13: [(1, "Keyboard", 6), (2, "Mouse", 4)],
    14: [(1, "Keyboard", 9000), (2, "Mouse", 3000)],
    15: [(1, "Keyboard", 2), (2, "Mouse", 2)],
    16: [(3, "Stand")], 17: [(1, "Accessories", 12000)],
    18: [(3, 6000)], 19: [(1,)], 20: [(Decimal("1.5"),)],
}
