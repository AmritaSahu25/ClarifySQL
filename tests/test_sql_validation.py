"""Hand-written PostgreSQL policy fixtures. These tests never connect to a database."""
from pathlib import Path

import pytest
from sqlglot import exp, parse_one

from app.db.schema_extractor import SchemaExtractionError
from app.services import sql_validation
from app.services.sql_validation import RejectionReason, SQLValidationError, validate_sql


def test_validates_join_aggregate_and_order_alias():
    query = validate_sql(
        "SELECT p.product_name, SUM(i.quantity) AS units FROM public.products p "
        "JOIN public.order_items i ON p.product_id = i.product_id "
        "WHERE p.product_name = 'Home Audio' GROUP BY p.product_name ORDER BY units DESC LIMIT 5;"
    )
    assert "WHERE p.product_name = %s" in query.sql
    assert query.parameters == ("Home Audio",)


def test_binds_string_literals_in_sql_order():
    query = validate_sql(
        "SELECT 'one; two' AS label, COUNT(*) FROM public.orders "
        "WHERE status = 'customer''s choice' HAVING COUNT(*) > 0"
    )
    assert query.sql == (
        "SELECT %s AS label, COUNT(*) FROM public.orders WHERE status = %s HAVING COUNT(*) > 0"
    )
    assert query.parameters == ("one; two", "customer's choice")


@pytest.mark.parametrize(("query", "reason"), [
    ("", RejectionReason.INVALID_SQL),
    ("SELECT COUNT( FROM public.orders", RejectionReason.INVALID_SQL),
    ("SELECT COUNT(*) FROM public.orders; SELECT COUNT(*) FROM public.products", RejectionReason.STATEMENT_COUNT),
    ("UPDATE public.orders SET status = 'completed'", RejectionReason.UNSUPPORTED_SYNTAX),
    ("SELECT order_id INTO report FROM public.orders", RejectionReason.UNSUPPORTED_SYNTAX),
    ("SELECT order_id FROM public.orders FOR UPDATE", RejectionReason.UNSUPPORTED_SYNTAX),
    ("SELECT order_id FROM public.orders WHERE order_id IN (SELECT order_id FROM public.orders)",
     RejectionReason.UNSUPPORTED_SYNTAX),
    ("SELECT order_id FROM orders", RejectionReason.DISALLOWED_RELATION),
    ("SELECT COUNT(*) FROM public.unreviewed", RejectionReason.DISALLOWED_RELATION),
    ("SELECT p.order_id FROM public.products p", RejectionReason.DISALLOWED_COLUMN),
    ("SELECT * FROM public.orders", RejectionReason.DISALLOWED_COLUMN),
    ("SELECT pg_backend_pid() FROM public.orders", RejectionReason.DISALLOWED_FUNCTION),
    ("SELECT order_id FROM public.orders WHERE status = %(status)s", RejectionReason.UNSUPPORTED_SYNTAX),
    ("SELECT order_id FROM public.orders LIMIT 10001", RejectionReason.UNSUPPORTED_SYNTAX),
])
def test_rejects_outside_policy(query, reason):
    with pytest.raises(SQLValidationError) as error:
        validate_sql(query)
    assert error.value.reason is reason
    assert str(error.value) == reason.value


def test_missing_policy_fails_closed(monkeypatch):
    def unavailable():
        raise SchemaExtractionError("internal snapshot detail")

    monkeypatch.setattr(sql_validation, "load_schema_metadata", unavailable)
    with pytest.raises(SQLValidationError, match="^policy_unavailable$"):
        validate_sql("SELECT order_id FROM public.orders")


_REPORTS = sorted((Path(__file__).resolve().parents[1] / "database/reference_queries").glob("*.sql"))


def test_reference_set_is_complete():
    assert [path.stem[:3] for path in _REPORTS] == [f"q{i:02}" for i in range(1, 21)]


@pytest.mark.parametrize("path", _REPORTS, ids=lambda path: path.stem)
def test_reference_reports_round_trip_without_execution(path):
    source = path.read_text(encoding="utf-8")
    original = parse_one(source, read="postgres")
    result = validate_sql(source, row_limit=101)
    assert set(result.relations) == {t.name for t in original.find_all(exp.Table) if t.db == "public"}
    assert result.sql.count("%s") == len(result.parameters)
    # Restore only these trusted fixture literals for an offline AST comparison.
    parts = result.sql.split("%s")
    restored = parts[0] + "".join(
        exp.Literal.string(value).sql(dialect="postgres") + part
        for value, part in zip(result.parameters, parts[1:], strict=True)
    )
    if not original.args.get("limit"):
        original.limit(101, copy=False)
    # PostgreSQL rendering adds a numeric cast for ROUND(AVG(...), scale).
    # Both fixture inputs (numeric amount and bigint count) average to numeric.
    if path.stem[:3] in {"q07", "q20"}:
        avg = original.find(exp.Round).this
        assert isinstance(avg, exp.Avg)
        avg.replace(exp.Cast(this=avg.copy(), to=exp.DataType.build("DECIMAL")))
    assert parse_one(restored, read="postgres") == original


def test_cte_and_nested_filters_preserve_binding_order():
    result = validate_sql(
        "WITH base AS (SELECT customer_id FROM public.customers WHERE city = 'Delhi') "
        "SELECT 'buyer' AS label FROM base b WHERE EXISTS (SELECT 1 FROM public.orders o "
        "WHERE o.customer_id = b.customer_id AND o.status = 'completed') LIMIT 200", row_limit=9
    )
    assert result.parameters == ("Delhi", "buyer", "completed")
    assert result.sql.endswith("LIMIT 9")
    assert result.relations == ("customers", "orders")


@pytest.mark.parametrize("sql", [
    "SELECT status FROM public.orders ORDER BY status COLLATE other",
    'SELECT status FROM public.orders ORDER BY status COLLATE "POSIX"',
    "SELECT ROUND(total_amount, 9) FROM public.orders",
    "SELECT total_amount::text FROM public.orders",
    "SELECT date_trunc('century', completed_at) FROM public.orders",
    "SELECT completed_at AT TIME ZONE 'UTC' FROM public.orders",
    "SELECT ROW_NUMBER() OVER (ORDER BY order_id) FROM public.orders",
    "SELECT DENSE_RANK() OVER (PARTITION BY status ORDER BY order_id) FROM public.orders",
    "SELECT DENSE_RANK() FROM public.orders",
    "SELECT o.status FROM public.orders o JOIN public.payments p USING (customer_id)",
    "SELECT o.status FROM public.orders o JOIN public.customers c USING (order_id)",
    "SELECT o.status FROM public.orders o JOIN public.payments p USING (order_id, order_id)",
    "SELECT o.status FROM public.orders o WHERE EXISTS (SELECT 1 FROM private.orders)",
    "SELECT o.status FROM public.orders o WHERE EXISTS (SELECT 1 FROM public.payments o)",
    "SELECT o.status FROM public.orders o WHERE EXISTS (SELECT 1 FROM public.payments p WHERE p.amount=o.amount)",
    "SELECT p.amount FROM public.orders o WHERE EXISTS (SELECT 1 FROM public.payments p)",
    "SELECT o.status FROM public.orders o WHERE EXISTS (SELECT 1 FROM public.payments WHERE customer_id=1)",
    "SELECT o.status FROM public.orders o WHERE EXISTS (SELECT 1 FROM public.orders a WHERE EXISTS "
    "(SELECT 1 FROM public.orders b WHERE EXISTS (SELECT 1 FROM public.orders c)))",
    "WITH x AS (SELECT order_id FROM public.orders) SELECT status FROM x",
    "WITH x AS (SELECT order_id FROM x) SELECT order_id FROM x",
    "WITH RECURSIVE x AS (SELECT order_id FROM public.orders) SELECT order_id FROM x",
    "WITH x AS (SELECT status, status FROM public.orders) SELECT status FROM x",
    "WITH x AS (SELECT COUNT(*) FROM public.orders) SELECT status FROM x",
    "WITH x AS (DELETE FROM public.orders RETURNING order_id) SELECT order_id FROM x",
    "WITH x AS (SELECT order_id FROM public.orders) SELECT order_id FROM private.x",
    "SELECT order_id FROM public.orders WHERE total_amount > (SELECT AVG(amount) FROM public.orders)",
    "SELECT order_id FROM public.orders WHERE total_amount > (SELECT amount FROM public.payments)",
    "SELECT order_id FROM (SELECT order_id FROM public.orders) AS d",
    "SELECT (order_id, status) FROM public.orders",
])
def test_rejects_unsupported_reporting_forms(sql):
    with pytest.raises(SQLValidationError):
        validate_sql(sql)


@pytest.mark.parametrize("sql", [
    "SELECT p.product_id, p.product_name, SUM(i.quantity) AS metric_value "
    "FROM public.products p JOIN public.order_items i ON p.product_id = i.product_id "
    "GROUP BY p.product_id, p.product_name ORDER BY metric_value DESC, p.product_id LIMIT 10",
    "WITH ranked AS (SELECT p.product_id, p.product_name, SUM(i.quantity) AS metric_value, "
    "DENSE_RANK() OVER (ORDER BY SUM(i.quantity) DESC) AS position_num "
    "FROM public.products p JOIN public.order_items i ON p.product_id = i.product_id "
    "GROUP BY p.product_id, p.product_name) SELECT product_id, product_name, metric_value "
    "FROM ranked WHERE position_num <= 3 ORDER BY metric_value DESC, product_id",
])
def test_prompt_ranking_shapes_are_supported(sql):
    assert validate_sql(sql).relations == ("order_items", "products")


@pytest.mark.parametrize(("sql", "kind"), [
    ("SELECT product_id FROM public.products ORDER BY product_id OFFSET 1", "Select"),
    ("SELECT product_id FROM (SELECT product_id FROM public.products) AS private_label", "Subquery"),
    ("SELECT product_id FROM public.products ORDER BY product_id FETCH FIRST 3 ROWS ONLY", "Fetch"),
])
def test_structural_rejections_report_only_node_type(sql, kind):
    with pytest.raises(SQLValidationError) as error:
        validate_sql(sql)
    assert error.value.node_type == kind
    assert str(error.value) == "unsupported_syntax"


@pytest.mark.parametrize("predicate", ["IS NULL", "IS NOT NULL"])
def test_completion_null_checks_preserve_polarity(predicate):
    sql = f"SELECT order_id FROM public.orders WHERE completed_at {predicate}"
    assert validate_sql(sql).sql == sql


def test_two_stage_sales_ranking_keeps_bindings_and_physical_tables():
    result = validate_sql(
        "WITH sales AS (SELECT o.order_id FROM public.orders o WHERE o.completed_at IS NOT NULL "
        "AND o.status = 'completed' AND EXISTS (SELECT 1 FROM public.payments p "
        "WHERE p.order_id = o.order_id AND p.status = 'successful' AND p.amount = o.total_amount)), "
        "totals AS (SELECT i.product_id, SUM(i.quantity) AS units FROM public.order_items i "
        "JOIN sales s ON s.order_id = i.order_id GROUP BY i.product_id) "
        "SELECT t.product_id, p.product_name, t.units FROM totals t "
        "JOIN public.products p ON p.product_id = t.product_id "
        "JOIN public.categories c ON c.category_id = p.category_id WHERE c.category_name = 'Books' "
        "ORDER BY t.units DESC, t.product_id", row_limit=101
    )
    assert result.parameters == ("completed", "successful", "Books")
    assert result.relations == ("categories", "order_items", "orders", "payments", "products")
    assert result.sql.count("%s") == 3
    assert "o.completed_at IS NOT NULL" in result.sql
    assert result.sql.endswith("LIMIT 101")


@pytest.mark.parametrize("sql", [
    "SELECT order_id FROM public.orders WHERE missing IS NOT NULL",
    "SELECT order_id FROM public.orders WHERE unapproved_fn(order_id) IS NOT NULL",
    "WITH a AS (SELECT order_id FROM public.orders), a AS (SELECT order_id FROM a) SELECT order_id FROM a",
    "WITH a AS (SELECT order_id FROM b), b AS (SELECT order_id FROM public.orders) SELECT order_id FROM a",
    "WITH a AS (SELECT order_id FROM public.orders), b AS (SELECT order_id FROM b) SELECT order_id FROM b",
    "WITH a AS (SELECT order_id FROM public.orders), b AS (SELECT status FROM a) SELECT status FROM b",
    "WITH a AS (SELECT order_id FROM public.orders), b AS (SELECT order_id FROM a) SELECT status FROM b",
    "WITH a AS (SELECT order_id FROM public.orders), b AS (SELECT order_id FROM private.orders) "
    "SELECT order_id FROM a",
    "WITH a AS (SELECT order_id FROM public.orders), b AS (DELETE FROM public.orders RETURNING order_id) "
    "SELECT order_id FROM a",
    "WITH a AS (SELECT order_id FROM public.orders), b AS (SELECT order_id FROM a), "
    "c AS (SELECT order_id FROM b) SELECT order_id FROM c",
    "WITH a AS (WITH b AS (SELECT order_id FROM public.orders) SELECT order_id FROM b) SELECT order_id FROM a",
])
def test_reporting_extensions_fail_closed(sql):
    with pytest.raises(SQLValidationError):
        validate_sql(sql)
