"""Construct the configured provider only when explicitly requested."""
from app.core.config import LLMSettings, get_llm_settings
from app.llm.base import IntentProvider, LLMProvider
from app.llm.gemini import GeminiProvider


def create_provider(settings: LLMSettings | None = None) -> LLMProvider:
    """LLMSettings validates the supported provider name before construction."""
    return GeminiProvider(settings if settings is not None else get_llm_settings())


def create_intent_provider(settings: LLMSettings | None = None) -> IntentProvider:
    """Opt in independently of the candidate generator."""
    return GeminiProvider(settings if settings is not None else get_llm_settings())
