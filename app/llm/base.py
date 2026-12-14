"""The synchronous boundary between generation services and model adapters."""

from typing import Protocol

from app.llm.models import GenerationRequest, GenerationResponse


class LLMProvider(Protocol):
    """Adapters validate their output before returning and never execute SQL."""

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        """Return a candidate or unsupported answer. Raise ProviderError on failure."""
        ...
