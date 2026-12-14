"""Orchestrate baseline and assisted generation through an injected provider."""
from app.llm.base import LLMProvider
from app.schemas.clarification import ClarificationState
from app.schemas.intent import ClearIntent
from app.schemas.sql_generation import GenerationMetadata, SQLGenerationResult
from app.services.prompt_builder import (
    ASSISTED_PROMPT_VERSION, PROMPT_VERSION, build_assisted_request, build_baseline_request,
)
from app.services.schema_context import SCHEMA_VERSION, SchemaSource


class SQLGenerator:
    def __init__(self, provider: LLMProvider, *, provider_name: str, model: str):
        self._provider = provider
        self._metadata = GenerationMetadata(provider=provider_name, model=model,
                                            schema_version=SCHEMA_VERSION, prompt_version=PROMPT_VERSION)

    def generate(self, question: str, *, source: SchemaSource = "snapshot") -> SQLGenerationResult:
        request = build_baseline_request(question, source=source)
        response = self._provider.generate(request)
        return SQLGenerationResult(response=response, metadata=self._metadata)



    def generate_assisted(self, state: ClarificationState) -> SQLGenerationResult | ClarificationState:
        """Generate for clear or resolved intent. Return other dialogue states as-is."""
        if not isinstance(state, ClearIntent):
            return state

        request = build_assisted_request(state)
        response = self._provider.generate(request)
        metadata = self._metadata.model_copy(update={"prompt_version": ASSISTED_PROMPT_VERSION})
        return SQLGenerationResult(response=response, metadata=metadata)
