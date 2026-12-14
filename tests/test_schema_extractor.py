import json
import os
from unittest.mock import MagicMock

import psycopg
import pytest

from app.db import schema_extractor as extractor
from scripts import extract_schema as cli


def contract():
    return json.loads(extractor.CONTRACT.read_text(encoding="utf-8"))


def test_contract_has_only_expected_paths():
    tables = contract()["tables"]
    assert sorted(tables) == list(extractor.TABLES)
    assert sum(len(t["columns"]) for t in tables.values()) == 35
    assert all(len(t["primary_key"]) == 1 for t in tables.values())
    assert tables["order_items"]["unique_keys"] == [["order_id", "product_id"]]
    assert {(table, fk["columns"][0], fk["references_table"], fk["references_columns"][0])
            for table, meta in tables.items() for fk in meta["foreign_keys"]} == {
        ("orders", "customer_id", "customers", "customer_id"),
        ("products", "category_id", "categories", "category_id"),
        ("order_items", "order_id", "orders", "order_id"),
        ("order_items", "product_id", "products", "product_id"),
        ("payments", "order_id", "orders", "order_id"),
    }


@pytest.mark.parametrize("field", ["columns", "primary_key", "foreign_keys"])
def test_incomplete_metadata_is_refused(monkeypatch, field):
    broken = contract()
    broken["tables"]["orders"][field].clear()
    context = MagicMock()
    monkeypatch.setattr(extractor, "get_connection", lambda: context)
    monkeypatch.setattr(extractor, "_read_catalog", lambda _: broken)
    with pytest.raises(extractor.SchemaExtractionError, match="differs"):
        extractor.extract_schema()
    conn = context.__enter__.return_value
    assert "READ ONLY" in conn.execute.call_args_list[0].args[0]
    context.__exit__.assert_called_once()


def test_safe_cli_failure(monkeypatch, capsys):
    def unavailable():
        raise psycopg.OperationalError("private diagnostic")

    monkeypatch.setattr(extractor, "get_connection", unavailable)
    assert cli.main() == 1
    output = capsys.readouterr()
    assert not output.out
    assert "failed" in output.err and "private diagnostic" not in output.err


def test_empty_schema(empty_db):
    assert extractor._read_catalog(empty_db)["tables"] == {}


def test_unrelated_table_and_external_reference_excluded(schema_db):
    schema_db.execute("CREATE TABLE public.decoy(id bigint PRIMARY KEY)")
    schema_db.execute("ALTER TABLE public.orders ADD FOREIGN KEY (customer_id) REFERENCES public.decoy")
    assert extractor._read_catalog(schema_db) == contract()


@pytest.mark.skipif(os.getenv("CLARIFYSQL_RUN_METADATA_TESTS") != "1",
                    reason="Requires initialized isolated app connection")
def test_read_only_app_metadata(monkeypatch, capsys):
    for key, value in {
        "DB_HOST": "127.0.0.1", "DB_PORT": os.environ["CLARIFYSQL_TEST_PORT"],
        "DB_NAME": "clarifysql_test", "DB_USER": "clarifysql_app",
        "DB_PASSWORD": os.environ["CLARIFYSQL_TEST_APP_PASSWORD"],
    }.items():
        monkeypatch.setenv(key, value)
    result = extractor.extract_schema()
    assert result == contract()
    columns = {c["name"]: c for c in result["tables"]["orders"]["columns"]}
    assert columns["completed_at"]["nullable"]
    assert columns["total_amount"] == {
        "name": "total_amount", "type": "numeric(12,2)", "nullable": False,
        "precision": 12, "scale": 2, "identity": False,
    }
    assert cli.main() == 0
    first = capsys.readouterr().out
    assert json.loads(first) == result
    assert cli.main() == 0
    assert capsys.readouterr().out == first
