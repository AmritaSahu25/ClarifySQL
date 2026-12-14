"""Construct the configured provider only when explicitly requested."""
from app.core.config import LLMSettings, get_llm_settings
from app.llm.base import LLMProvider
from app.llm.gemini import GeminiProvider


def create_provider(settings: LLMSettings | None = None) -> LLMProvider:
    """LLMSettings validates the supported provider name before construction."""
    return GeminiProvider(settings if settings is not None else get_llm_settings())
