"""Print approved metadata as JSON on stdout, or a safe diagnostic on stderr."""
import json
import sys

from app.db.schema_extractor import SchemaExtractionError, extract_schema


def main() -> int:
    try:
        metadata = extract_schema()
    except SchemaExtractionError as exc:
        print(f"Schema extraction failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(metadata, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
