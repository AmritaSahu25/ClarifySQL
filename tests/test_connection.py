
import pytest

from app.db.connection import get_connection


def test_database_connection():
    with get_connection() as conn:
        result = conn.execute(
            "SELECT current_database(), current_user"
        ).fetchone()

        assert result == ("clarifysql_dev", "clarifysql_app")


def test_database_query_execution():
    with get_connection() as conn:
        result = conn.execute(
            "SELECT %s::integer + %s::integer",
            (10, 20),
        ).fetchone()

        assert result == (30,)


def test_connection_closes_after_success():
    with get_connection() as conn:
        assert conn.closed is False

    assert conn.closed is True


def test_connection_closes_after_exception():
    with pytest.raises(RuntimeError, match="Simulated failure"):
        with get_connection() as conn:
            assert conn.closed is False

            raise RuntimeError("Simulated failure")

    assert conn.closed is True
