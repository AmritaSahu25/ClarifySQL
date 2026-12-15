"""Install the frozen synthetic snapshot once. No resets, grants or schema changes."""
import argparse

import psycopg
from pydantic import ValidationError

from app.db.connection import get_connection
from scripts.generate_data import Dataset, fingerprint, generate
from scripts.init_db import DATABASES
from scripts.verify_data import IntegrityError, require, validate

# Fixed identifiers only. Each column list starts with the database-generated key.
COLUMNS = {
    "customers": "customer_id full_name email city state created_at",
    "categories": "category_id category_name description",
    "products": "product_id category_id product_name sku unit_price is_active created_at",
    "orders": "order_id customer_id order_date status total_amount completed_at cancelled_at",
    "order_items": "order_item_id order_id product_id quantity unit_price",
    "payments": "payment_id order_id transaction_reference payment_method status amount payment_date",
}
PARENTS = {"products": ("categories",), "orders": ("customers",),
           "order_items": ("orders", "products"), "payments": ("orders",)}
SNAPSHOT = "6952cb5562aa48e650dea4f3d78da1d32d12717e5ff7ae164464186e12bce6fc"


def check_target(conn: psycopg.Connection, target: str, *, reading: bool) -> None:
    role = "clarifysql_app" if reading else "clarifysql_loader"
    identity = conn.execute("""
        SELECT current_database(), current_user, session_user,
               rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
               OR has_schema_privilege('public','CREATE')
               OR has_database_privilege(current_database(),'CREATE,TEMP')
        FROM pg_catalog.pg_roles WHERE rolname=current_user
    """).fetchone()
    require((target in DATABASES or target == "clarifysql") and identity == (target, role, role, False),
            "Unexpected target or role privileges")


def read_snapshot(conn: psycopg.Connection) -> Dataset:
    """Translate real identity values back to stable, one-based logical keys."""
    data: Dataset = {}
    maps = {}
    for table, fields in COLUMNS.items():
        columns = fields.split()
        rows = conn.execute(
            f"SELECT {', '.join(columns)} FROM public.{table} ORDER BY {columns[0]}"
        ).fetchall()
        maps[table] = {row[0]: n for n, row in enumerate(rows, 1)}
        data[table] = []
        for _, *values in rows:
            for i, parent in enumerate(PARENTS.get(table, ())):
                values[i] = maps[parent].get(values[i], 0)
            data[table].append(tuple(values))
    return data


def verify(conn: psycopg.Connection) -> str:
    rows = read_snapshot(conn)
    validate(rows)
    digest = fingerprint(rows)
    require(digest == SNAPSHOT, "Database differs from frozen snapshot")
    return digest


def seed(conn: psycopg.Connection, target: str) -> str:
    with conn.transaction():
        conn.execute("SET LOCAL search_path = pg_catalog")
        conn.execute("SET LOCAL lock_timeout = '5s'")
        check_target(conn, target, reading=False)
        conn.execute("SELECT pg_advisory_xact_lock(22001)")
        for table in COLUMNS:
            require(conn.execute(f"SELECT 1 FROM public.{table} LIMIT 1").fetchone() is None,
                    "Target already contains data")
        data = generate()
        validate(data)
        require(fingerprint(data) == SNAPSHOT, "Generator differs from frozen snapshot")

        # Identity sequences can advance even on rollback. Never reset or assume their values.
        keys = {}
        for table, fields in COLUMNS.items():
            pk, *columns = fields.split()
            with conn.cursor() as cursor:
                with cursor.copy(f"COPY public.{table} ({', '.join(columns)}) FROM STDIN") as stream:
                    for row in data[table]:
                        values = list(row)
                        for i, parent in enumerate(PARENTS.get(table, ())):
                            values[i] = keys[parent][values[i] - 1]
                        stream.write_row(values)
            if table in ("customers", "categories", "products", "orders"):
                keys[table] = [row[0] for row in conn.execute(
                    f"SELECT {pk} FROM public.{table} ORDER BY {pk}")]
                require(len(keys[table]) == len(data[table]), "Unexpected identity count")
        return verify(conn)


def main(*, verify_only: bool = False) -> int:
    parser = argparse.ArgumentParser(description="Verify snapshot" if verify_only else __doc__)
    parser.add_argument("--database", required=True, choices=DATABASES)
    target = parser.parse_args().database
    try:
        with get_connection() as conn:
            if verify_only:
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                check_target(conn, target, reading=True)
                digest = verify(conn)
            else:
                digest = seed(conn, target)
    except IntegrityError as exc:
        print(f"Snapshot refused: {exc}")
        return 1
    except (psycopg.Error, ValidationError, OSError):
        print("Snapshot operation failed. Check configuration, schema and access.")
        return 1
    print(f"Verified {target} snapshot v1.0 SHA-256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
