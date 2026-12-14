"""Read the approved v1 relationship graph. Never inspect business rows."""
import json
from pathlib import Path

import psycopg
from pydantic import ValidationError

from app.db.connection import get_connection

TABLES = ("categories", "customers", "order_items", "orders", "payments", "products")
CONTRACT = Path(__file__).with_name("schema_v1.json")

# Restrict both catalog queries to ordinary, readable public tables.
_RELATIONS = """
    SELECT c.oid, c.relname
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relkind = 'r'
      AND c.relname = ANY(%s::name[])
      AND has_schema_privilege(n.oid, 'USAGE')
      AND has_table_privilege(c.oid, 'SELECT')
"""
_COLUMNS = f"""
    WITH approved AS ({_RELATIONS})
    SELECT t.relname, a.attname, format_type(a.atttypid, a.atttypmod),
           NOT a.attnotnull, a.attidentity = 'a',
           i.numeric_precision, i.numeric_scale
    FROM approved t JOIN pg_attribute a ON a.attrelid = t.oid
    JOIN information_schema.columns i
      ON i.table_schema = 'public' AND i.table_name = t.relname AND i.column_name = a.attname
    WHERE a.attnum > 0 AND NOT a.attisdropped
    ORDER BY t.relname COLLATE "C", a.attnum
"""
_KEYS = f"""
    WITH approved AS ({_RELATIONS})
    SELECT child.relname, k.contype,
           ARRAY(SELECT a.attname FROM unnest(k.conkey) WITH ORDINALITY AS x(num, pos)
                 JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = x.num
                 ORDER BY x.pos)::text[],
           parent.relname,
           ARRAY(SELECT a.attname FROM unnest(k.confkey) WITH ORDINALITY AS x(num, pos)
                 JOIN pg_attribute a ON a.attrelid = parent.oid AND a.attnum = x.num
                 ORDER BY x.pos)::text[]
    FROM pg_constraint k JOIN approved child ON child.oid = k.conrelid
    LEFT JOIN approved parent ON parent.oid = k.confrelid
    WHERE k.contype IN ('p', 'u', 'f') AND k.convalidated AND k.conenforced
      AND (k.contype <> 'f' OR parent.oid IS NOT NULL)
    ORDER BY child.relname COLLATE "C", k.contype, k.conkey
"""


class SchemaExtractionError(RuntimeError):
    """No complete approved snapshot can be provided."""


def _read_catalog(conn: psycopg.Connection) -> dict:
    tables = {}
    for table, name, kind, nullable, identity, precision, scale in conn.execute(
        _COLUMNS, (list(TABLES),)
    ):
        entry = tables.setdefault(table, {
            "columns": [], "primary_key": [], "unique_keys": [], "foreign_keys": []
        })
        column = {"name": name, "type": kind, "nullable": nullable, "identity": identity}
        if kind.startswith("numeric("):
            column.update(precision=precision, scale=scale)
        entry["columns"].append(column)

    for table, key_type, local, parent, remote in conn.execute(_KEYS, (list(TABLES),)):
        if table not in tables:
            raise SchemaExtractionError("Incomplete column metadata.")
        if key_type == "p":
            tables[table]["primary_key"] = local
        elif key_type == "u":
            tables[table]["unique_keys"].append(local)
        else:
            tables[table]["foreign_keys"].append({
                "columns": local, "references_table": parent, "references_columns": remote,
                "relationship": "many-to-one",
            })
    return {"schema_version": "1.0", "schema": "public", "tables": tables}


def extract_schema() -> dict:
    """Return fresh JSON-compatible metadata or fail without exposing partial results."""
    try:
        expected = json.loads(CONTRACT.read_text(encoding="utf-8"))
        with get_connection() as conn:
            with conn.transaction():
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                conn.execute("SET LOCAL search_path = pg_catalog")
                metadata = _read_catalog(conn)
    except (psycopg.Error, ValidationError, OSError, ValueError):
        raise SchemaExtractionError("Cannot read schema metadata or its v1 contract.") from None
    if metadata != expected:
        raise SchemaExtractionError("Approved schema is missing, inaccessible or differs from v1.")
    return metadata
