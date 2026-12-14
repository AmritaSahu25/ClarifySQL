"""Generate one unexecuted baseline candidate as JSON."""
import argparse
import sys

from pydantic import ValidationError

from app.core.config import LLMConfigurationError, get_llm_settings
from app.db.schema_extractor import SchemaExtractionError
from app.llm.exceptions import ProviderError
from app.llm.factory import create_provider
from app.services.sql_generator import SQLGenerator


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--question", required=True)
    parser.add_argument("--schema-source", choices=("snapshot", "live"), default="snapshot")
    parser.add_argument("--allow-live-gemini", action="store_true", required=True,
                        help="Authorize sending this question and approved context to Gemini.")
    args = parser.parse_args(argv)
    try:
        settings = get_llm_settings()
        generator = SQLGenerator(create_provider(settings), provider_name=settings.llm_provider,
                                 model=settings.gemini_model)
        result = generator.generate(args.question, source=args.schema_source)
    except ProviderError as exc:
        print(f"Generation failed ({exc.reason.value}).", file=sys.stderr)
        return 1
    except (ValidationError, SchemaExtractionError, LLMConfigurationError, OSError):
        print("Check the question, configuration and schema source.", file=sys.stderr)
        return 1
    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
