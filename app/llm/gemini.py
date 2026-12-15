"""Synchronous Gemini Developer API adapter for structured intent and SQL responses."""
from time import sleep

import httpx2
from google import genai
from google.genai import errors, types

from app.core.config import LLMSettings
from app.llm.exceptions import ProviderError, ProviderFailure as Failure
from app.llm.models import Contract, GenerationRequest, GenerationResponse, IntentProposal, parse_structured


def _api_failure(exc: errors.APIError) -> Failure:
    details = exc.details.get("error", {}) if isinstance(exc.details, dict) else {}
    info = details.get("details") if isinstance(details, dict) else None
    entries = [item for item in info if isinstance(item, dict)] if isinstance(info, list) else []
    if exc.code in (401, 403) or any(item.get("reason") == "API_KEY_INVALID" for item in entries):
        return Failure.AUTHENTICATION
    if exc.code == 404:
        return Failure.MODEL_UNAVAILABLE
    if exc.code in (408, 504):
        return Failure.TIMEOUT
    if exc.code == 429:
        # A short-window throttle may include an explicit retry hint. Surface it
        # to the caller without retrying or consuming more quota.
        if any(item.get("@type") == "type.googleapis.com/google.rpc.RetryInfo" for item in entries):
            return Failure.RATE_LIMIT
        return Failure.QUOTA
    if exc.code in (500, 502, 503):
        return Failure.UNAVAILABLE
    return Failure.UNKNOWN


def _decode(reply: types.GenerateContentResponse) -> str:
    feedback = reply.prompt_feedback
    if feedback and feedback.block_reason not in (None, "BLOCKED_REASON_UNSPECIFIED"):
        raise ProviderError(Failure.BLOCKED)
    if not reply.candidates or len(reply.candidates) != 1:
        raise ProviderError(Failure.INVALID_RESPONSE)
    candidate = reply.candidates[0]
    if candidate.finish_reason in {
        "SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "MODEL_ARMOR",
    }:
        raise ProviderError(Failure.BLOCKED)
    if candidate.finish_reason != "STOP" or not candidate.content:
        raise ProviderError(Failure.INVALID_RESPONSE)
    parts = [p for p in candidate.content.parts or [] if not p.thought]
    if not parts or any(p.text is None for p in parts):
        raise ProviderError(Failure.INVALID_RESPONSE)
    return "".join(p.text for p in parts)


class GeminiProvider:
    def __init__(self, settings: LLMSettings) -> None:
        self._settings = settings

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        return self._request(request, GenerationResponse)

    def extract_intent(self, request: GenerationRequest) -> IntentProposal:
        return self._request(request, IntentProposal)

    def _request[T: Contract](self, request: GenerationRequest, schema: type[T]) -> T:
        settings = self._settings
        options = types.HttpOptions(
            base_url="https://generativelanguage.googleapis.com",
            timeout=settings.llm_timeout_seconds * 1000,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
        config = types.GenerateContentConfig(
            system_instruction=request.system_instruction,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
            max_output_tokens=settings.llm_max_output_tokens,
            candidate_count=1,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        for attempt in range(settings.llm_max_retries + 1):
            try:
                with genai.Client(
                    api_key=settings.gemini_api_key.get_secret_value(),
                    enterprise=False, http_options=options,
                ) as client:
                    reply = client.models.generate_content(
                        model=settings.gemini_model, contents=request.question, config=config,
                    )
                    return parse_structured(_decode(reply), schema)
            except ProviderError:
                raise
            except errors.APIError as exc:
                reason = _api_failure(exc)
            except (TimeoutError, httpx2.TimeoutException):
                reason = Failure.TIMEOUT
            except httpx2.NetworkError:
                reason = Failure.UNAVAILABLE
            except Exception:
                reason = Failure.UNKNOWN
            if reason not in (Failure.TIMEOUT, Failure.UNAVAILABLE) or attempt == settings.llm_max_retries:
                raise ProviderError(reason)
            sleep(0.5 * 2**attempt)
        raise AssertionError("Unreachable retry state")
