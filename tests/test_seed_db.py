"""Run separately on an initialized, empty, isolated test schema."""
import os
from unittest.mock import MagicMock

import psycopg
import pytest

from scripts import seed_db
from scripts.verify_data import IntegrityError


@pytest.mark.parametrize("database,role,elevated", [
    ("clarifysql_dev", "clarifysql_loader", False),
    ("clarifysql_test", "clarifysql_app", False),
    ("clarifysql_test", "clarifysql_loader", True),
])
def test_wrong_identity_refused(database, role, elevated):
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = (database, role, role, elevated)
    with pytest.raises(IntegrityError, match="target"):
        seed_db.seed(conn, "clarifysql_test")
    assert conn.execute.call_count == 3


@pytest.fixture
def loader():
    if os.getenv("CLARIFYSQL_RUN_SEED_TESTS") != "1":
        pytest.skip("Requires an initialized isolated loader target")
    with psycopg.connect(
        host="127.0.0.1", port=int(os.environ["CLARIFYSQL_SEED_PORT"]),
        dbname="clarifysql_test", user="clarifysql_loader",
        password=os.environ["CLARIFYSQL_TEST_LOADER_PASSWORD"], connect_timeout=5,
    ) as conn:
        with conn.transaction(force_rollback=True):
            seed_db.check_target(conn, "clarifysql_test", reading=False)
            yield conn


def test_late_failure_and_retry(loader, monkeypatch):
    def fail_verification(conn):
        assert conn.execute("SELECT count(*) FROM public.payments").fetchone() == (5000,)
        raise IntegrityError("Injected failure")

    with monkeypatch.context() as patch:
        patch.setattr(seed_db, "verify", fail_verification)
        with pytest.raises(IntegrityError, match="Injected"):
            seed_db.seed(loader, "clarifysql_test")
    for table in seed_db.COLUMNS:
        assert loader.execute(f"SELECT 1 FROM public.{table} LIMIT 1").fetchone() is None
    assert seed_db.seed(loader, "clarifysql_test") == seed_db.SNAPSHOT
    with pytest.raises(IntegrityError, match="already contains"):
        seed_db.seed(loader, "clarifysql_test")
    assert seed_db.verify(loader) == seed_db.SNAPSHOT


def test_partly_populated_database_is_preserved(loader):
    loader.execute("INSERT INTO public.categories(category_name) VALUES ('Keep me')")
    with pytest.raises(IntegrityError, match="already contains"):
        seed_db.seed(loader, "clarifysql_test")
    assert loader.execute("SELECT category_name FROM public.categories").fetchall() == [("Keep me",)]
    assert loader.execute("SELECT count(*) FROM public.customers").fetchone() == (0,)
