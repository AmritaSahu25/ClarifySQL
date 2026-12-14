"""Execute reviewed SQL fixtures through the restricted reporting boundary."""
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import psycopg

from app.db.connection import get_connection
from app.services.sql_validation import validate_sql

MAX_RESULT_ROWS = 100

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


def execute_reviewed_query(sql: str) -> QueryResult:
    """Run a reviewed fixture. Neither generation path calls this entry point."""
    query = validate_sql(sql, row_limit=MAX_RESULT_ROWS + 1)

    try:
        with get_connection() as connection, connection.transaction():
            connection.execute("SET TRANSACTION READ ONLY")
            connection.execute("SET LOCAL search_path = pg_catalog")
            connection.execute("SET LOCAL statement_timeout = '2s'")
            connection.execute("SET LOCAL lock_timeout = '500ms'")
            connection.execute("SET LOCAL transaction_timeout = '5s'")

            if connection.execute(_CHECK_ROLE).fetchone() != (True,):
                raise SQLExecutionError(ExecutionFailure.UNSAFE_CONNECTION)
            for relation in query.relations:
                if connection.execute(_CHECK_RELATION, (relation,)).fetchone() != (True,):
                    raise SQLExecutionError(ExecutionFailure.UNSAFE_CONNECTION)

            cursor = connection.execute(query.sql, query.parameters or None)
            rows = cursor.fetchmany(MAX_RESULT_ROWS + 1)
            columns = tuple(column.name for column in cursor.description or ())
            return QueryResult(columns, tuple(rows[:MAX_RESULT_ROWS]), len(rows) > MAX_RESULT_ROWS)
    except (psycopg.errors.QueryCanceled, psycopg.errors.LockNotAvailable, psycopg.errors.TransactionTimeout):
        raise SQLExecutionError(ExecutionFailure.TIMEOUT) from None
    except psycopg.Error:
        raise SQLExecutionError(ExecutionFailure.DATABASE_ERROR) from None
