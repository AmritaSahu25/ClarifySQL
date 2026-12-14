"""Build versioned baseline and assisted provider requests."""
from importlib.resources import files

from app.llm.models import GenerationRequest
from app.schemas.intent import ClearIntent
from app.services.schema_context import SchemaSource, build_schema_context

PROMPT_VERSION = "1.0"
ASSISTED_PROMPT_VERSION = "assisted-1.0"


def _system_instruction(template_name: str, source: SchemaSource) -> str:
    prompts = files("app.prompts")
    rules = prompts.joinpath("business_rules_v1.txt").read_text(encoding="utf-8")
    template = prompts.joinpath(template_name).read_text(encoding="utf-8")
    return template.format(business_rules=rules.format(schema_context=build_schema_context(source)))


def build_baseline_request(question: str, *, source: SchemaSource = "snapshot") -> GenerationRequest:
    instruction = _system_instruction("baseline_v1.txt", source)
    return GenerationRequest(system_instruction=instruction, question=question)


def build_assisted_request(resolved: ClearIntent) -> GenerationRequest:
    """Send only the resolved intent as user data, using the audited snapshot."""
    return GenerationRequest(
        system_instruction=_system_instruction("assisted_v1.txt", "snapshot"),
        question=resolved.intent.model_dump_json(),
    )
