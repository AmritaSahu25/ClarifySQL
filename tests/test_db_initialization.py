from unittest.mock import MagicMock

import psycopg
import pytest

from scripts import init_db


@pytest.mark.parametrize("database,user,elevated,create", [
    ("clarifysql_dev", "clarifysql_owner", False, True),
    ("clarifysql_test", "clarifysql_app", False, True),
    ("clarifysql_test", "clarifysql_owner", True, True),
    ("clarifysql_test", "clarifysql_owner", False, False),
])
def test_unsafe_target_stops_before_ddl(database, user, elevated, create):
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = (database, user, user, elevated, create)
    with pytest.raises(init_db.InitializationError):
        init_db.initialize(conn, "clarifysql_test")
    assert conn.execute.call_count == 3


def test_repeat_preserves_data(schema_db):
    schema_db.execute("INSERT INTO public.categories(category_name) VALUES ('Books')")
    with pytest.raises(init_db.InitializationError, match="contains relations"):
        init_db.initialize(schema_db, "clarifysql_test")
    assert schema_db.execute("SELECT category_name FROM public.categories").fetchall() == [("Books",)]


def test_partial_failure_rolls_back(empty_db, monkeypatch, tmp_path):
    broken = tmp_path / "broken.sql"
    broken.write_text("CREATE TABLE public.partial_install(id integer); SELECT 1/0;")
    monkeypatch.setattr(init_db, "SCHEMA", broken)
    with pytest.raises(psycopg.errors.DivisionByZero):
        init_db.initialize(empty_db, "clarifysql_test")
    assert empty_db.execute("SELECT to_regclass('public.partial_install')").fetchone() == (None,)


def test_structure(schema_db):
    assert schema_db.execute("""
        SELECT count(*), count(*) FILTER (WHERE is_identity='YES')
        FROM information_schema.columns WHERE table_schema='public'
    """).fetchone() == (35, 6)
    assert schema_db.execute("""
        SELECT count(*) FILTER (WHERE contype='p'), count(*) FILTER (WHERE contype='f')
        FROM pg_constraint WHERE connamespace='public'::regnamespace
    """).fetchone() == (6, 5)
    indexes = schema_db.execute("""
        SELECT indexname FROM pg_indexes WHERE schemaname='public'
    """).fetchall()
    assert {name for name, in indexes} >= {
        "products_category_idx", "orders_customer_date_idx", "orders_date_idx",
        "orders_completed_idx", "items_product_idx", "payments_history_idx",
        "payments_one_capture", "payments_one_pending", "order_items_order_id_product_id_key",
    }
