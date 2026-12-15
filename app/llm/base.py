"""The synchronous boundary between generation services and model adapters."""

from typing import Protocol

from app.llm.models import GenerationRequest, GenerationResponse, IntentProposal


class LLMProvider(Protocol):
    """Adapters validate their output before returning and never execute SQL."""

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        """Return a candidate or unsupported answer. Raise ProviderError on failure."""
        ...


class IntentProvider(Protocol):
    """Separate from SQL generation so intent extraction can be enabled alone."""

    def extract_intent(self, request: GenerationRequest) -> IntentProposal:
        ...
