"""Offline coverage for the intent-only Gemini boundary."""
import json
from unittest.mock import Mock

import httpx2
import pytest

from app.core.config import LLMSettings
from app.llm import factory, gemini
from app.llm.exceptions import ProviderError, ProviderFailure
from app.llm.models import IntentProposal, parse_structured
from app.schemas.clarification import ClarificationReply, PendingClarification
from app.schemas.intent import ClearIntent, UnsupportedIntent
from app.services.clarification import apply_reply, start_clarification


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected outbound connection")
    monkeypatch.setattr("socket.socket.connect", forbidden)
    monkeypatch.setattr("psycopg.connect", forbidden)


def proposal(report, **overrides):
    return dict(report=report, limit=None, grouping=None, category=None, period=None) | overrides


def propose(question, report, **kwargs):
    provider = Mock()
    provider.extract_intent.return_value = IntentProposal(**proposal(report, **kwargs))
    return start_clarification(question, intent_factory=lambda: provider)


@pytest.mark.parametrize("question", [
    "Top customers", "Revenue by month", "Top products last month", "Profit",
    "Which items have the highest margins?", "", "x" * 2001,
])
def test_rules_and_hard_stops_do_not_load_provider(question):
    load = Mock(side_effect=AssertionError("Unnecessary provider call"))
    start_clarification(question, intent_factory=load)
    load.assert_not_called()


@pytest.mark.parametrize("fields", [
    {"report": "unknown"}, {"sql": "private-canary"}, {"question": "private-canary"},
    {"period": "last decade"}, {"limit": True}, {"limit": 0}, {"grouping": "weekly"},
    {"category": "Books"}, {"report": "unsupported", "period": "last year"},
])
def test_rejects_untrusted_model_fields(fields):
    raw = json.dumps(proposal("top customers") | fields)
    with pytest.raises(ProviderError) as error:
        parse_structured(raw, IntentProposal)
    assert error.value.reason == ProviderFailure.INVALID_RESPONSE
    assert "private-canary" not in str(error.value)


@pytest.mark.parametrize(("question", "report", "fields"), [
    ("My best buyers last year", "top customers", {}),
    ("My best buyers last quarter", "top customers", {"period": "last year"}),
    ("Who are my best buyers?", "top customers", {"limit": 5}),
    ("Our 7 most valuable buyers", "top customers", {"limit": 3}),
    ("What sold best in Books?", "top products", {}),
    ("What sold best in Books?", "top products", {"category": "Toys"}),
    ("Show weekly turnover", "revenue trends", {"grouping": "daily"}),
    ("Which items sold poorly?", "unsupported", {}),
    ("Compare 2024 with 2025", "revenue", {}),
    ("Our best buyers in Mumbai", "top customers", {}),
    ("Show turnover yesterday", "revenue", {}),
    ("Which buyers were most valuable last week?", "top customers", {}),
])
def test_scope_conflicts_never_advance(question, report, fields):
    assert isinstance(propose(question, report, **fields), UnsupportedIntent)


def test_product_scope_and_review():
    state = propose("Which 3 items brought in the most money in Books last month?",
                    "top products by revenue", category="Books", limit=3, period="last month")
    assert state.assessment.ambiguity.field == "confirmation"
    intent = state.assessment.intent
    assert intent.filters.category == "Books"
    assert intent.metric.value == "product_revenue"
    assert intent.ranking.limit == 3
    assert intent.period.start.isoformat() == "2025-12-01"


def test_real_sdk_serializes_intent_only_through_memory_transport(monkeypatch):
    question = "Who are my most valuable customers?"
    settings = LLMSettings(_env_file=None, llm_provider="gemini", gemini_api_key="offline-test-key",
                           gemini_model="gemini-test", llm_max_retries=0,
                           llm_timeout_seconds=4, llm_max_output_tokens=256)
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx2.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(proposal("top customers"))}]},
        }]})

    sdk = gemini.genai.Client
    with httpx2.Client(transport=httpx2.MockTransport(handle), trust_env=False) as http:
        def local_client(**kwargs):
            kwargs["http_options"].httpx_client = http
            return sdk(**kwargs)

        monkeypatch.setattr(gemini.genai, "Client", local_client)
        state = start_clarification(question, intent_factory=lambda: factory.create_intent_provider(settings))
        for field, answer in [("metric", "Total spending"), ("period", "Last year"),
                              ("limit", "Top 10"), ("confirmation", "confirm")]:
            assert isinstance(state, PendingClarification)
            assert state.assessment.ambiguity.field == field
            state = apply_reply(state, ClarificationReply(question_id=state.question.id, answer=answer))
    assert isinstance(state, ClearIntent)
    assert state.intent.metric.value == "customer_spend"
    assert state.intent.ranking.limit == 10
    payload, = requests
    assert payload["contents"][0]["parts"][0]["text"] == question
    instruction = payload["systemInstruction"]["parts"][0]["text"]
    assert "intent extraction v1.0" in instruction
    assert question not in instruction and "public.orders" not in instruction
    assert "offline-test-key" not in json.dumps(payload)
    schema = payload["generationConfig"]["responseJsonSchema"]
    assert set(schema["required"]) == {"report", "period", "grouping", "category", "limit"}
    assert "sql" not in schema["properties"]


def test_local_runner_requires_opt_in_and_restores_offline_defaults(monkeypatch):
    from scripts import serve_intent

    def inspect_app(app, **kwargs):
        assert kwargs == dict(host="127.0.0.1", port=8000, workers=1, access_log=False)
        assert app.state.intent_factory is factory.create_intent_provider
        assert app.state.candidate_factory is None
        raise RuntimeError("Simulated startup failure")

    run = Mock(side_effect=inspect_app)
    monkeypatch.setattr(serve_intent.uvicorn, "run", run)
    with pytest.raises(SystemExit):
        serve_intent.main([])
    run.assert_not_called()
    with pytest.raises(RuntimeError, match="Simulated startup failure"):
        serve_intent.main(["--allow-live-gemini"])
    assert serve_intent.app.state.intent_factory is None


def test_report_vocabulary_remains_in_sync_with_local_rules():
    from app.services.intent_analyzer import assess_intent

    reports = IntentProposal.model_json_schema()["properties"]["report"]["enum"]
    for report in reports:
        assessment = assess_intent(report)
        assert isinstance(assessment, UnsupportedIntent) == (report == "unsupported"), report


def test_fallback_cannot_return_sql_or_override_a_session():
    from app.llm.models import GenerationResponse

    provider = Mock()
    provider.extract_intent.return_value = GenerationResponse(
        status="candidate", sql="SELECT 1", interpretation="Unexpected SQL", assumptions=[],
    )
    with pytest.raises(ProviderError) as error:
        start_clarification("Most valuable shoppers?", intent_factory=lambda: provider)
    assert error.value.reason == ProviderFailure.INVALID_RESPONSE
