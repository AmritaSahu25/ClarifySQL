"""Mock the restricted boundary with hand-written queries."""
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import psycopg
import pytest

from app.services import sql_executor
from app.services.sql_executor import ExecutionFailure, SQLExecutionError, execute_reviewed_query
from app.services.sql_validation import SQLValidationError

_QUERY = "SELECT order_id FROM public.orders WHERE status = 'completed' ORDER BY order_id"


@pytest.fixture
def db(monkeypatch):
    connection = MagicMock()
    connection.__enter__.return_value = connection
    cursor = Mock()
    cursor.fetchone.return_value = (True,)
    cursor.description = (SimpleNamespace(name="order_id"),)
    cursor.fetchmany.return_value = [(number,) for number in range(101)]
    connection.execute.return_value = cursor
    connect = Mock(return_value=connection)
    monkeypatch.setattr(sql_executor, "get_connection", connect)
    return connect, connection, cursor


def test_invalid_sql_never_connects(db):
    connect, _, _ = db
    with pytest.raises(SQLValidationError):
        execute_reviewed_query("DELETE FROM public.orders")
    connect.assert_not_called()


def test_checks_transaction_and_permissions_then_caps_result(db):
    _, connection, cursor = db
    result = execute_reviewed_query(_QUERY)
    commands = connection.execute.call_args_list
    assert [command.args[0] for command in commands[:5]] == [
        "SET TRANSACTION READ ONLY", "SET LOCAL search_path = pg_catalog",
        "SET LOCAL statement_timeout = '2s'", "SET LOCAL lock_timeout = '500ms'",
        "SET LOCAL transaction_timeout = '5s'",
    ]
    assert commands[5].args == (sql_executor._CHECK_ROLE,)
    assert commands[6].args == (sql_executor._CHECK_RELATION, ("orders",))
    assert commands[7].args == (
        "SELECT order_id FROM public.orders WHERE status = %s ORDER BY order_id LIMIT 101",
        ("completed",),
    )
    cursor.fetchmany.assert_called_once_with(101)
    assert result.columns == ("order_id",)
    assert result.rows == tuple((n,) for n in range(100))
    assert result.truncated
    connection.transaction.assert_called_once()
    connection.__exit__.assert_called_once()


@pytest.mark.parametrize("security_checks", [[(False,)], [(True,), None]])
def test_security_failure_stops_before_candidate(db, security_checks):
    _, connection, cursor = db
    cursor.fetchone.side_effect = security_checks
    with pytest.raises(SQLExecutionError) as error:
        execute_reviewed_query(_QUERY)
    assert error.value.reason is ExecutionFailure.UNSAFE_CONNECTION
    assert connection.execute.call_count == 5 + len(security_checks)
    cursor.fetchmany.assert_not_called()


@pytest.mark.parametrize(("database_error", "reason"), [
    (psycopg.errors.QueryCanceled("internal detail"), ExecutionFailure.TIMEOUT),
    (psycopg.errors.LockNotAvailable("internal detail"), ExecutionFailure.TIMEOUT),
    (psycopg.errors.TransactionTimeout("internal detail"), ExecutionFailure.TIMEOUT),
    (psycopg.OperationalError("internal detail"), ExecutionFailure.DATABASE_ERROR),
])
def test_database_error_is_sanitized(db, database_error, reason):
    _, connection, cursor = db
    connection.execute.side_effect = [cursor] * 7 + [database_error]
    with pytest.raises(SQLExecutionError) as error:
        execute_reviewed_query(_QUERY)
    assert error.value.reason is reason
    assert str(error.value) == reason.value
    connection.__exit__.assert_called_once()


def test_keeps_smaller_explicit_limit(db):
    _, connection, cursor = db
    cursor.fetchmany.return_value = [(1,), (2,)]
    result = execute_reviewed_query(_QUERY + " LIMIT 2")
    assert connection.execute.call_args.args[0].endswith("LIMIT 2")
    assert result.rows == ((1,), (2,))
    assert not result.truncated
