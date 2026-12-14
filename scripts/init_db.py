"""One-shot, owner-only schema installation. Never grants access or clears data."""

import argparse
from pathlib import Path

import psycopg
from pydantic import ValidationError

from app.db.connection import get_connection

DATABASES = ("clarifysql_test", "clarifysql_dev")
ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "database/schema/001_initial_schema.sql"
TABLES = ("categories", "customers", "order_items", "orders", "payments", "products")


class InitializationError(RuntimeError):
    """Unsafe target or unexpected schema."""


def initialize(conn: psycopg.Connection, target: str) -> None:
    """Install atomically, using a savepoint if the caller owns a transaction."""
    with conn.transaction():
        conn.execute("SET LOCAL search_path = pg_catalog")
        conn.execute("SET LOCAL lock_timeout = '5s'")
        identity = conn.execute(
            """SELECT current_database(), current_user, session_user,
                      rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls,
                      has_schema_privilege('public', 'CREATE')
               FROM pg_roles WHERE rolname = current_user"""
        ).fetchone()
        if target not in DATABASES or identity != (
            target, "clarifysql_owner", "clarifysql_owner", False, True
        ):
            raise InitializationError("Unexpected database or owner privileges.")

        conn.execute("SELECT pg_advisory_xact_lock(22001)")
        if conn.execute(
            "SELECT 1 FROM pg_class WHERE relnamespace = 'public'::regnamespace LIMIT 1"
        ).fetchone():
            raise InitializationError("Public schema contains relations. Nothing replaced.")

        conn.execute(SCHEMA.read_text(encoding="utf-8"))
        installed = conn.execute(
            """SELECT relname FROM pg_class
               WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'
               ORDER BY relname COLLATE "C" """
        ).fetchall()
        if tuple(row[0] for row in installed) != TABLES:
            raise InitializationError("Unexpected table set.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, choices=DATABASES)
    args = parser.parse_args()
    try:
        with get_connection() as conn:
            initialize(conn, args.database)
    except InitializationError as exc:
        print(f"Initialization refused: {exc}")
        return 1
    except (OSError, ValidationError, psycopg.Error):
        print("Initialization failed. Check connection, schema file and owner access.")
        return 1
    print(f"Installed six tables in {args.database}. No grants applied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
