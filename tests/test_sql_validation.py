"""Hand-written PostgreSQL policy fixtures. These tests never connect to a database."""
import pytest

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
