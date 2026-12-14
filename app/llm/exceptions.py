"""Provider failures that callers can handle without SDK exception details."""

from enum import StrEnum


class ProviderFailure(StrEnum):
    AUTHENTICATION = "authentication"
    MODEL_UNAVAILABLE = "model_unavailable"
    TIMEOUT = "timeout"
    RATE_LIMIT = "rate_limit"
    QUOTA = "quota"
    UNAVAILABLE = "unavailable"
    BLOCKED = "blocked"
    INVALID_RESPONSE = "invalid_response"
    UNKNOWN = "unknown"


class ProviderError(RuntimeError):
    """Only expose a known failure category, never a raw provider response."""

    def __init__(self, reason: ProviderFailure) -> None:
        if not isinstance(reason, ProviderFailure):
            raise TypeError("Expected a provider failure category.")
        self.reason = reason
        super().__init__(f"Provider failure: {reason.value}")
