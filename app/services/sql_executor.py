"""Restricted reporting for reviewed fixtures and isolated candidate evaluation."""
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
import json
from typing import Any

import psycopg

from app.db.connection import get_connection
from app.schemas.sql_generation import SQLGenerationResult
from app.services.sql_validation import validate_sql

MAX_RESULT_ROWS = 100
BENCHMARK_ROWS = 200  # Frozen snapshot product count.
MAX_RESULT_BYTES = 256 * 1024
_FETCH_SIZE = 8

# Both the login and effective role must be the dedicated reader, with no
# memberships or privileges that could add write or object creation access.
_CHECK_ROLE = """
SELECT current_user = 'clarifysql_app'
   AND session_user = current_user
   AND current_setting('transaction_read_only') = 'on'
   AND NOT (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls)
   AND NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE member = r.oid)
   AND NOT has_database_privilege(current_database(), 'CREATE,TEMP')
   AND NOT has_schema_privilege('public', 'CREATE')
FROM pg_roles AS r
WHERE r.rolname = current_user
"""

# Ordinary, non-inherited tables only. Views, foreign tables, partitioned
# tables and row policies introduce execution paths outside this policy.
_CHECK_RELATION = """
SELECT c.relkind = 'r'
   AND NOT c.relrowsecurity
   AND NOT EXISTS (SELECT 1 FROM pg_inherits WHERE inhparent = c.oid OR inhrelid = c.oid)
   AND c.relowner <> (SELECT oid FROM pg_roles WHERE rolname = current_user)
   AND has_table_privilege(c.oid, 'SELECT')
   AND NOT has_table_privilege(c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
   AND NOT has_any_column_privilege(c.oid, 'INSERT,UPDATE,REFERENCES')
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relname = %s
"""


class ExecutionFailure(StrEnum):
    UNSAFE_CONNECTION = "unsafe_connection"
    TIMEOUT = "timeout"
    RESULT_TOO_LARGE = "result_too_large"
    DATABASE_ERROR = "database_error"


class SQLExecutionError(RuntimeError):
    def __init__(self, reason: ExecutionFailure):
        self.reason = reason
        super().__init__(reason.value)


@dataclass(frozen=True)
class QueryResult:
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...] = field(repr=False)
    truncated: bool


def _encoded_size(values: tuple[Any, ...]) -> int:
    # Keep native values for callers. Measure dates and decimals as strings.
    encoded = json.dumps(values, ensure_ascii=False, separators=(",", ":"), default=str, allow_nan=False)
    return len(encoded.encode("utf-8"))


def _read_result(cursor: psycopg.ServerCursor, row_limit: int) -> QueryResult:
    if not cursor.description:
        raise SQLExecutionError(ExecutionFailure.DATABASE_ERROR)
    columns = tuple(column.name for column in cursor.description)
    # Compact UTF-8 JSON representation of [columns, [row, ...]].
    size = _encoded_size(columns) + 5
    if size > MAX_RESULT_BYTES:
        raise SQLExecutionError(ExecutionFailure.RESULT_TOO_LARGE)
    rows = []
    while batch := cursor.fetchmany(_FETCH_SIZE):
        for row in batch:
            if len(rows) == row_limit:
                return QueryResult(columns, tuple(rows), True)
            size += _encoded_size(row) + int(bool(rows))
            if size > MAX_RESULT_BYTES:
                raise SQLExecutionError(ExecutionFailure.RESULT_TOO_LARGE)
            rows.append(row)
    return QueryResult(columns, tuple(rows), False)


def execute_reviewed_query(sql: str) -> QueryResult:
    """Run a reviewed fixture. Neither generation path calls this entry point."""
    return _execute(sql, get_connection)


def evaluate_candidate(
    result: SQLGenerationResult, *, port: int, password: str, benchmark: bool = False,
) -> QueryResult | None:
    """Internal evaluation only. Unsupported responses have no result."""
    if result.response.status != "candidate" or not result.response.sql:
        return None
    if type(port) is not int or not 1 <= port <= 65535 or not password.strip():
        raise SQLExecutionError(ExecutionFailure.UNSAFE_CONNECTION)

    def isolated_reader() -> psycopg.Connection:
        return psycopg.connect(
            host="127.0.0.1", hostaddr="127.0.0.1", port=port, user="clarifysql_app",
            dbname="clarifysql_test", password=password, connect_timeout=5,
        )

    return _execute(result.response.sql, isolated_reader, isolated=True, benchmark=benchmark)


def evaluate_hosted_candidate(result: SQLGenerationResult, *, reader: Callable[[], psycopg.Connection]) -> QueryResult | None:
    """Run through the standard display limits using the configured hosted reader."""
    if result.response.status != "candidate" or not result.response.sql:
        return None
    return _execute(result.response.sql, reader, hosted=True)


def _execute(
    sql: str, connect: Callable[[], psycopg.Connection], *, isolated: bool = False, benchmark: bool = False, hosted: bool = False,
) -> QueryResult:
    row_limit = BENCHMARK_ROWS if isolated and benchmark is True else MAX_RESULT_ROWS
    query = validate_sql(sql, row_limit=row_limit + 1)

    try:
        with connect() as connection, connection.transaction():
            connection.execute("SET TRANSACTION READ ONLY")
            connection.execute("SET LOCAL search_path = pg_catalog")
            connection.execute("SET LOCAL statement_timeout = '2s'")
            connection.execute("SET LOCAL lock_timeout = '500ms'")
            connection.execute("SET LOCAL transaction_timeout = '5s'")

            if hosted:
                if connection.execute("SELECT current_database()").fetchone() != ("clarifysql",):
                    raise SQLExecutionError(ExecutionFailure.UNSAFE_CONNECTION)
                connection.execute("SET LOCAL TIME ZONE 'UTC'")
            if isolated:
                target = connection.execute(
                    "SELECT current_database(), host(inet_server_addr())"
                ).fetchone()
                if target != ("clarifysql_test", "127.0.0.1"):
                    raise SQLExecutionError(ExecutionFailure.UNSAFE_CONNECTION)
                connection.execute("SET LOCAL TIME ZONE 'UTC'")
            if connection.execute(_CHECK_ROLE).fetchone() != (True,):
                raise SQLExecutionError(ExecutionFailure.UNSAFE_CONNECTION)
            for relation in query.relations:
                if connection.execute(_CHECK_RELATION, (relation,)).fetchone() != (True,):
                    raise SQLExecutionError(ExecutionFailure.UNSAFE_CONNECTION)

            with connection.cursor(name="reviewed_report", scrollable=False) as cursor:
                cursor.execute(query.sql, query.parameters or None)
                return _read_result(cursor, row_limit)
    except (psycopg.errors.QueryCanceled, psycopg.errors.LockNotAvailable, psycopg.errors.TransactionTimeout):
        raise SQLExecutionError(ExecutionFailure.TIMEOUT) from None
    except (psycopg.Error, ValueError, OverflowError, OSError):
        raise SQLExecutionError(ExecutionFailure.DATABASE_ERROR) from None
