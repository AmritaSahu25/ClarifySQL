"""Provider contract checks with no SDK initialization, network or database."""

import json

import pytest
from pydantic import ValidationError

from app.llm.base import LLMProvider
from app.llm.exceptions import ProviderError, ProviderFailure
from app.llm.models import GenerationRequest, GenerationResponse, parse_response


CANDIDATE = {
    "status": "candidate",
    "sql": "SELECT COUNT(*) FROM public.customers;",
    "interpretation": "Count registered customers.",
    "assumptions": [],
}


def test_structural_provider_contract():
    class FakeProvider:
        def generate(self, request: GenerationRequest) -> GenerationResponse:
            assert request.question == "How many customers?"
            assert request.system_instruction == "Use the supplied context."
            return parse_response(json.dumps(CANDIDATE))

    provider: LLMProvider = FakeProvider()
    request = GenerationRequest(
        system_instruction="Use the supplied context.", question=" How many customers? "
    )
    assert request.question not in repr(request)
    assert request.system_instruction not in repr(request)
    answer = provider.generate(request)
    assert answer.model_dump(mode="json") == CANDIDATE
    assert answer.sql not in repr(answer)


@pytest.mark.parametrize("change", [
    {"question": ""}, {"question": "  "}, {"question": "x" * 2001},
    {"system_instruction": " "}, {"system_instruction": "x" * 32769},
    {"question": 1}, {"api_key": "forbidden"},
])
def test_bad_request(change):
    fields = {"question": "Question", "system_instruction": "Context"}
    with pytest.raises(ValidationError):
        GenerationRequest.model_validate(fields | change)


def test_unsupported_is_a_valid_answer():
    response = parse_response(json.dumps({
        "status": "unsupported", "sql": None,
        "interpretation": "Cost data is unavailable.", "assumptions": [],
    }))
    assert response.sql is None
    assert response.status == "unsupported"


def test_immutable_assumptions_round_trip():
    values = [" Rank by units. "]
    answer = GenerationResponse.model_validate(CANDIDATE | {"assumptions": values})
    values.clear()
    assert answer.assumptions == ("Rank by units.",)
    assert parse_response(answer.model_dump_json()) == answer
    with pytest.raises(ValidationError):
        answer.status = "unsupported"


@pytest.mark.parametrize("field", CANDIDATE)
def test_every_response_field_required(field):
    payload = CANDIDATE.copy()
    del payload[field]
    with pytest.raises(ValidationError):
        GenerationResponse.model_validate(payload)


@pytest.mark.parametrize("change", [
    {"status": "error"}, {"status": "unsupported"}, {"sql": None}, {"sql": "  "},
    {"sql": 123}, {"sql": "x" * 16385}, {"interpretation": "\t"},
    {"interpretation": "x" * 1001}, {"assumptions": "none"}, {"assumptions": [False]},
    {"assumptions": [" "]}, {"assumptions": ["x" * 501]}, {"assumptions": ["x"] * 11},
    {"provider": "fake"}, {"execution_status": "executed"}, {"metadata": {}},
])
def test_bad_model_response(change):
    with pytest.raises(ProviderError) as exc:
        parse_response(json.dumps(CANDIDATE | change))
    assert exc.value.reason is ProviderFailure.INVALID_RESPONSE


@pytest.mark.parametrize("raw", [
    "", "null", "[]", "private invalid text", "{} {}", "x" * 65537,
    '{"status":"unsupported",' + json.dumps(CANDIDATE)[1:],
    json.dumps(CANDIDATE | {"interpretation": "private text", "sql": None}),
])
def test_parse_failure_is_sanitized(raw):
    with pytest.raises(ProviderError) as exc:
        parse_response(raw)
    assert str(exc.value) == "Provider failure: invalid_response"
    assert exc.value.__context__ is None


def test_provider_failure_requires_known_category():
    with pytest.raises(TypeError):
        ProviderError("private diagnostic")


def test_json_schema_has_only_model_owned_fields():
    schema = GenerationResponse.model_json_schema()
    assert set(schema["properties"]) == set(schema["required"]) == set(CANDIDATE)
    assert schema["additionalProperties"] is False
    assert schema["properties"]["assumptions"]["type"] == "array"
