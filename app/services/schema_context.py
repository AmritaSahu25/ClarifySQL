"""Render only the audited v1 metadata, on request."""
import hashlib
import json
from typing import Literal

from app.db import schema_extractor

SchemaSource = Literal["snapshot", "live"]
SCHEMA_VERSION = "1.0"
# Canonical metadata digest recorded by the Phase 2 audit.
_V1_DIGEST = "5063c0f2e0b36b5e2d8aac2105cf73c03301995f8c8f80464ba5f48c1d1fb226"


def load_schema_metadata(source: SchemaSource = "snapshot") -> dict:
    if source == "live":
        metadata = schema_extractor.extract_schema()
    elif source == "snapshot":
        try:
            metadata = json.loads(schema_extractor.CONTRACT.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise schema_extractor.SchemaExtractionError("Cannot read the schema snapshot.") from None
    else:
        raise ValueError("Unknown schema source.")

    canonical = json.dumps(metadata, sort_keys=True).encode()
    if hashlib.sha256(canonical).hexdigest() != _V1_DIGEST:
        raise schema_extractor.SchemaExtractionError("Metadata differs from the approved v1 snapshot.")

    return metadata


def build_schema_context(source: SchemaSource = "snapshot") -> str:
    metadata = load_schema_metadata(source)
    lines = []
    for table, details in sorted(metadata["tables"].items()):
        columns = [
            f"{column['name']} {column['type']}" + (" nullable" if column["nullable"] else " required")
            for column in details["columns"]
        ]
        lines.append(f"public.{table} ({', '.join(columns)})")
        lines.append("  primary key (" + ", ".join(details["primary_key"]) + ")")
        for key in details["unique_keys"]:
            lines.append("  unique (" + ", ".join(key) + ")")
        for fk in details["foreign_keys"]:
            local = ", ".join(fk["columns"])
            remote = ", ".join(fk["references_columns"])
            lines.append(f"  ({local}) -> public.{fk['references_table']} ({remote}) [many-to-one]")
    return "\n".join(lines)
