"""Offline adapter and factory tests. Replace the SDK constructor before each call."""
from unittest.mock import MagicMock

import httpx2
import pytest
from google.genai import errors, types

from app.core.config import LLMSettings
from app.llm import factory, gemini
from app.llm.exceptions import ProviderError, ProviderFailure as F
from app.llm.models import GenerationRequest, GenerationResponse

REQUEST = GenerationRequest(system_instruction="Use approved schema.", question="Count customers?")
ANSWER = '{"status":"candidate","sql":"SELECT 1","interpretation":"Example","assumptions":[]}'


def reply(text=ANSWER, finish="STOP"):
    return types.GenerateContentResponse(candidates=[types.Candidate(
        finish_reason=finish, content=types.Content(parts=[types.Part(text=text)])
    )])


@pytest.fixture
def setup(monkeypatch):
    settings = LLMSettings(_env_file=None, gemini_api_key="offline-test-key",
                           gemini_model="gemini-test", llm_provider="gemini",
                           llm_max_retries=2, llm_max_output_tokens=128, llm_timeout_seconds=4)
    constructor = MagicMock()
    monkeypatch.setattr(gemini.genai, "Client", constructor)
    delay = MagicMock()
    monkeypatch.setattr(gemini, "sleep", delay)
    method = constructor.return_value.__enter__.return_value.models.generate_content
    return settings, constructor, method, delay


def test_factory_and_request(setup, monkeypatch):
    settings, constructor, method, _ = setup
    load = MagicMock(return_value=settings)
    monkeypatch.setattr(factory, "get_llm_settings", load)
    provider = factory.create_provider()
    load.assert_called_once_with()
    constructor.assert_not_called()
    method.return_value = reply()
    assert provider.generate(REQUEST).sql == "SELECT 1"
    args = method.call_args.kwargs
    assert args["contents"] == REQUEST.question and args["model"] == "gemini-test"
    config = args["config"]
    assert config.system_instruction == REQUEST.system_instruction
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == GenerationResponse.model_json_schema()
    assert config.max_output_tokens == 128 and config.automatic_function_calling.disable
    options = constructor.call_args.kwargs["http_options"]
    assert options.timeout == 4000 and options.retry_options.attempts == 1
    constructor.return_value.__exit__.assert_called_once()


def api_error(code, detail=None):
    return errors.APIError(code, {"error": {"message": "private diagnostic", "details": [detail or {}]}})


@pytest.mark.parametrize("error,reason,count", [
    (api_error(401), F.AUTHENTICATION, 1), (api_error(403), F.AUTHENTICATION, 1),
    (api_error(400, {"reason": "API_KEY_INVALID"}), F.AUTHENTICATION, 1),
    (api_error(404), F.MODEL_UNAVAILABLE, 1), (api_error(429), F.QUOTA, 1),
    (api_error(429, {"@type": "type.googleapis.com/google.rpc.RetryInfo"}), F.RATE_LIMIT, 1),
    (api_error(503), F.UNAVAILABLE, 3), (api_error(504), F.TIMEOUT, 3),
    (httpx2.ReadTimeout("private diagnostic"), F.TIMEOUT, 3),
    (httpx2.ConnectError("private diagnostic"), F.UNAVAILABLE, 3),
    (RuntimeError("private diagnostic"), F.UNKNOWN, 1),
])
def test_failures(setup, error, reason, count):
    settings, constructor, method, delay = setup
    method.side_effect = error
    with pytest.raises(ProviderError) as exc:
        factory.create_provider(settings).generate(REQUEST)
    assert exc.value.reason == reason and exc.value.__context__ is None
    assert "private" not in str(exc.value)
    assert method.call_count == constructor.return_value.__exit__.call_count == count
    assert delay.call_count == count - 1


@pytest.mark.parametrize("response,reason", [
    (types.GenerateContentResponse(), F.INVALID_RESPONSE),
    (types.GenerateContentResponse(prompt_feedback={"block_reason": "SAFETY"}), F.BLOCKED),
    (reply(finish="SAFETY"), F.BLOCKED), (reply(finish="MAX_TOKENS"), F.INVALID_RESPONSE),
    (reply("bad JSON"), F.INVALID_RESPONSE), (reply("{}"), F.INVALID_RESPONSE),
    (types.GenerateContentResponse(candidates=[types.Candidate(finish_reason="STOP")]), F.INVALID_RESPONSE),
])
def test_unusable_reply(setup, response, reason):
    settings, _, method, delay = setup
    method.return_value = response
    with pytest.raises(ProviderError) as exc:
        factory.create_provider(settings).generate(REQUEST)
    assert exc.value.reason == reason
    delay.assert_not_called()


def test_recovers_and_accepts_unsupported(setup):
    settings, _, method, delay = setup
    method.side_effect = [api_error(502), reply(
        '{"status":"unsupported","sql":null,"interpretation":"Cost unavailable","assumptions":[]}'
    )]
    assert factory.create_provider(settings).generate(REQUEST).status == "unsupported"
    delay.assert_called_once_with(0.5)


def test_sdk_wire_format_with_in_memory_transport(monkeypatch):
    import json

    def handle(request):
        assert request.url.host == "generativelanguage.googleapis.com"
        payload = json.loads(request.content)
        assert payload["contents"][0]["parts"][0]["text"] == REQUEST.question
        assert payload["systemInstruction"]["parts"][0]["text"] == REQUEST.system_instruction
        assert payload["generationConfig"]["responseJsonSchema"]["required"] == [
            "status", "sql", "interpretation", "assumptions",
        ]
        return httpx2.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": ANSWER}]},
        }]})

    sdk_client = gemini.genai.Client
    with httpx2.Client(transport=httpx2.MockTransport(handle), trust_env=False) as transport:
        def local_client(**kwargs):
            kwargs["http_options"].httpx_client = transport
            return sdk_client(**kwargs)

        monkeypatch.setattr(gemini.genai, "Client", local_client)
        settings = LLMSettings(_env_file=None, gemini_api_key="offline-test-key",
                               gemini_model="gemini-test", llm_provider="gemini",
                               llm_timeout_seconds=4, llm_max_retries=0, llm_max_output_tokens=128)
        assert factory.create_provider(settings).generate(REQUEST).sql == "SELECT 1"
