"""Mock the restricted boundary with hand-written queries."""
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import psycopg
import pytest

from app.llm.models import GenerationResponse
from app.services import sql_executor
from app.services.clarification import start_clarification
from app.services.sql_generator import SQLGenerator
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
    cursor.fetchmany.side_effect = [
        [(n,) for n in range(start, min(start + 8, 101))] for start in range(0, 101, 8)
    ]
    connection.cursor.return_value.__enter__.return_value = cursor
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
    connection.cursor.assert_called_once_with(name="reviewed_report", scrollable=False)
    assert cursor.execute.call_args.args == (
        "SELECT order_id FROM public.orders WHERE status = %s ORDER BY order_id LIMIT 101",
        ("completed",),
    )
    assert [call.args for call in cursor.fetchmany.call_args_list] == [(8,)] * 13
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
    connection.cursor.assert_not_called()
    cursor.fetchmany.assert_not_called()


@pytest.mark.parametrize(("database_error", "reason"), [
    (psycopg.errors.QueryCanceled("internal detail"), ExecutionFailure.TIMEOUT),
    (psycopg.errors.LockNotAvailable("internal detail"), ExecutionFailure.TIMEOUT),
    (psycopg.errors.TransactionTimeout("internal detail"), ExecutionFailure.TIMEOUT),
    (psycopg.OperationalError("internal detail"), ExecutionFailure.DATABASE_ERROR),
])
def test_database_error_is_sanitized(db, database_error, reason):
    _, connection, cursor = db
    cursor.execute.side_effect = database_error
    with pytest.raises(SQLExecutionError) as error:
        execute_reviewed_query(_QUERY)
    assert error.value.reason is reason
    assert str(error.value) == reason.value
    connection.__exit__.assert_called_once()


def test_keeps_smaller_explicit_limit(db):
    _, connection, cursor = db
    cursor.fetchmany.side_effect = [[(1,), (2,)], []]
    result = execute_reviewed_query(_QUERY + " LIMIT 2")
    assert cursor.execute.call_args.args[0].endswith("LIMIT 2")
    assert result.rows == ((1,), (2,))
    assert not result.truncated


@pytest.mark.parametrize("extra", [0, -1])
def test_utf8_budget_counts_headers_and_row_separators(db, monkeypatch, extra):
    _, connection, cursor = db
    budget = len('[["order_id"],[["\u20b9"],[2]]]'.encode("utf-8"))
    monkeypatch.setattr(sql_executor, "MAX_RESULT_BYTES", budget + extra)
    cursor.fetchmany.side_effect = [[("\u20b9",)], [(2,)], []]
    if extra == 0:
        assert execute_reviewed_query(_QUERY).rows == (("\u20b9",), (2,))
    else:
        with pytest.raises(SQLExecutionError, match="^result_too_large$"):
            execute_reviewed_query(_QUERY)
        assert cursor.fetchmany.call_count == 2
        assert connection.transaction.return_value.__exit__.call_args.args[0] is SQLExecutionError
    connection.cursor.return_value.__exit__.assert_called_once()


def test_header_alone_can_exceed_budget(db, monkeypatch):
    _, _, cursor = db
    monkeypatch.setattr(sql_executor, "MAX_RESULT_BYTES", 8)
    with pytest.raises(SQLExecutionError, match="^result_too_large$"):
        execute_reviewed_query(_QUERY)
    cursor.fetchmany.assert_not_called()


@pytest.mark.parametrize("failure", [ValueError("private"), psycopg.OperationalError("private")])
def test_failure_mid_fetch_discards_partial_result(db, failure):
    _, connection, cursor = db
    cursor.fetchmany.side_effect = [[(1,)], failure]
    with pytest.raises(SQLExecutionError, match="^database_error$"):
        execute_reviewed_query(_QUERY)
    connection.cursor.return_value.__exit__.assert_called_once()
    connection.__exit__.assert_called_once()


def test_exact_row_limit_is_complete(db):
    _, _, cursor = db
    cursor.fetchmany.side_effect = [[(i,)] for i in range(100)] + [[]]
    result = execute_reviewed_query(_QUERY)
    assert len(result.rows) == 100
    assert not result.truncated


@pytest.fixture
def evaluation(db, monkeypatch):
    default, connection, cursor = db
    default.side_effect = AssertionError("Default database must never be used")
    connect = Mock(return_value=connection)
    monkeypatch.setattr(psycopg, "connect", connect)
    cursor.fetchone.side_effect = [("clarifysql_test", "127.0.0.1"), (True,), (True,)]
    cursor.fetchmany.side_effect = [[(12,)], []]
    return connect, connection, cursor


def generate(sql, assisted=False):
    provider = Mock()
    provider.generate.return_value = GenerationResponse(
        status="candidate" if sql else "unsupported", sql=sql, interpretation="Fixture", assumptions=[],
    )
    generator = SQLGenerator(provider, provider_name="mock", model="test")
    if assisted:
        return generator.generate_assisted(start_clarification("Orders placed"))
    return generator.generate("Orders placed")


def evaluate(candidate, port=54321):
    return sql_executor.evaluate_candidate(candidate, port=port, password="fixture")


@pytest.mark.parametrize("assisted", [False, True])
def test_candidate_reuses_restricted_execution(evaluation, assisted):
    connect, connection, cursor = evaluation
    candidate = generate("SELECT COUNT(*) FROM public.orders WHERE status = 'completed'", assisted)
    cursor.description = (SimpleNamespace(name="count"),)
    result = evaluate(candidate)
    connect.assert_called_once_with(
        host="127.0.0.1", hostaddr="127.0.0.1", port=54321, user="clarifysql_app",
        dbname="clarifysql_test", password="fixture", connect_timeout=5,
    )
    connection.execute.assert_any_call("SET TRANSACTION READ ONLY")
    connection.execute.assert_any_call(sql_executor._CHECK_ROLE)
    connection.execute.assert_any_call(sql_executor._CHECK_RELATION, ("orders",))
    cursor.execute.assert_called_once_with(
        "SELECT COUNT(*) FROM public.orders WHERE status = %s LIMIT 101", ("completed",)
    )
    assert result.rows == ((12,),)
    assert not result.truncated


def test_candidate_stops_before_connecting(evaluation):
    connect, _, _ = evaluation
    assert evaluate(generate(None)) is None
    with pytest.raises(SQLValidationError):
        evaluate(generate("SELECT * FROM public.orders"))
    with pytest.raises(SQLExecutionError, match="unsafe_connection"):
        evaluate(generate(_QUERY), port=0)
    connect.assert_not_called()


@pytest.mark.parametrize("checks", [
    [("clarifysql_dev", "127.0.0.1")],
    [("clarifysql_test", "192.0.2.1")],
    [("clarifysql_test", "127.0.0.1"), (False,)],
    [("clarifysql_test", "127.0.0.1"), (True,), (False,)],
])
def test_candidate_rejects_unsafe_target(evaluation, checks):
    _, connection, cursor = evaluation
    cursor.fetchone.side_effect = checks
    with pytest.raises(SQLExecutionError, match="unsafe_connection"):
        evaluate(generate(_QUERY))
    connection.cursor.assert_not_called()


def test_candidate_timeout_has_no_retry(evaluation):
    connect, _, cursor = evaluation
    cursor.fetchmany.side_effect = psycopg.errors.QueryCanceled("private details")
    with pytest.raises(SQLExecutionError, match="^timeout$"):
        evaluate(generate(_QUERY))
    connect.assert_called_once()
    cursor.execute.assert_called_once()


@pytest.mark.parametrize("count", [200, 201])
def test_isolated_benchmark_limit(evaluation, count):
    _, _, cursor = evaluation
    cursor.fetchmany.side_effect = [[(i,)] for i in range(count)] + [[]]
    result = sql_executor.evaluate_candidate(generate(_QUERY), port=54321, password="fixture", benchmark=True)
    assert cursor.execute.call_args.args[0].endswith("LIMIT 201")
    assert len(result.rows) == 200
    assert result.truncated == (count > 200)
