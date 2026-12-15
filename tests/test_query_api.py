"""Drive the production query API with fake providers and a controlled clock."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.db import schema_extractor
from app.llm.exceptions import ProviderError, ProviderFailure
from app.llm.models import GenerationResponse, IntentProposal
from app.main import app
from app.query_routes import get_candidate_factory, get_intent_factory, get_query_sessions
from app.services.query_sessions import QuerySessions
from app.services.sql_generator import SQLGenerator


@pytest.fixture
def api(monkeypatch):
    now = [0.0]
    provider = Mock()
    factory = Mock(return_value=SQLGenerator(provider, provider_name="mock", model="test"))
    forbidden = Mock(side_effect=AssertionError("Query API attempted a PostgreSQL connection"))
    monkeypatch.setattr(schema_extractor, "get_connection", forbidden)
    monkeypatch.setattr("psycopg.connect", forbidden)
    sessions = QuerySessions(ttl=10, capacity=2, clock=lambda: now[0])
    monkeypatch.setitem(app.dependency_overrides, get_query_sessions, lambda: sessions)
    monkeypatch.setitem(app.dependency_overrides, get_candidate_factory, lambda: factory)
    with TestClient(app) as client:
        yield client, now, factory, provider


def start(client, question):
    response = client.post("/queries", json={"question": question})
    assert response.status_code == 200
    return response.json()


def reply_payload(pending, answer):
    return {
        "session_id": pending["session_id"],
        "question_id": pending["clarification"]["question"]["id"],
        "answer": answer,
    }


def mock_candidate(provider, sql):
    provider.generate.return_value = GenerationResponse(
        status="candidate", sql=sql, interpretation="Fixture", assumptions=[],
    )


def test_default_offline_resolves_without_provider(api, monkeypatch):
    client, _, factory, provider = api
    monkeypatch.delitem(app.dependency_overrides, get_candidate_factory)
    ready = start(client, "Revenue by month")
    assert ready["status"] == "intent_ready"
    assert ready["intent"]["metric"] == "revenue"
    pending = start(client, "Best-selling products last month")
    response = client.post("/queries/clarifications", json=reply_payload(pending, "Units sold"))
    assert response.status_code == 200
    assert response.json()["intent"]["metric"] == "units_sold"
    assert response.json()["intent"]["period"]["start"] == "2025-12-01"
    factory.assert_not_called()
    provider.generate.assert_not_called()


def test_direct_candidate_and_rejected_candidate(api):
    client, _, _, provider = api
    mock_candidate(provider, "SELECT COUNT(*) FROM public.orders")
    data = start(client, "Orders placed")
    assert data["status"] == "candidate"
    assert data["result"]["metadata"]["execution_status"] == "not_executed"

    mock_candidate(provider, "SELECT COUNT(*) FROM public.orders; SELECT 1")
    data = start(client, "Orders placed")
    assert data["status"] == "rejected"
    assert data["reason"] == "statement_count"
    assert "result" not in data
    assert provider.generate.call_count == 2


def test_separate_sessions_retry_and_consume_once(api):
    client, _, factory, provider = api
    mock_candidate(provider, "SELECT product_id FROM public.products")
    first = start(client, 'Top products last month in category "Audio"')
    second = start(client, "Top products last year")
    cross = reply_payload(first, "Product revenue")
    cross["session_id"] = second["session_id"]
    assert client.post("/queries/clarifications", json=cross).status_code == 409

    invalid = reply_payload(first, "both")
    retry = client.post("/queries/clarifications", json=invalid).json()
    assert retry["status"] == "pending"
    assert retry["clarification"]["turn"] == 2
    assert retry["clarification"]["feedback"] == "invalid_choice"
    assert client.post("/queries/clarifications", json=invalid).status_code == 409
    factory.assert_not_called()

    valid = reply_payload(retry, "Product revenue")
    result = client.post("/queries/clarifications", json=valid).json()
    assert result["status"] == "candidate"
    assert result["intent"]["filters"]["category"] == "Audio"
    assert result["intent"]["period"]["start"] == "2025-12-01"
    assert client.post("/queries/clarifications", json=valid).status_code == 404
    provider.generate.assert_called_once()

    other = client.post("/queries/clarifications", json=reply_payload(second, "Units sold")).json()
    assert other["intent"]["metric"] == "units_sold"
    assert other["intent"]["filters"]["category"] is None
    assert other["intent"]["period"]["start"] == "2025-01-01"


def test_expiry_and_reset_release_capacity(api):
    client, now, factory, _ = api
    first = start(client, "Top products")
    second = start(client, "Best selling products")
    assert client.post("/queries", json={"question": "Top products"}).status_code == 503
    now[0] = 9.0
    retry = client.post("/queries/clarifications", json=reply_payload(first, "both")).json()
    assert retry["status"] == "pending"
    assert client.post("/queries/reset", json={"session_id": second["session_id"]}).status_code == 204
    assert client.post("/queries/clarifications", json=reply_payload(second, "units_sold")).status_code == 404
    now[0] = 10.0
    assert client.post("/queries/clarifications", json=reply_payload(retry, "units_sold")).status_code == 404
    assert start(client, "Top products")["status"] == "pending"
    factory.assert_not_called()


def test_invalid_input_errors_and_unresolved_state(api):
    client, _, factory, _ = api
    response = client.post("/queries", json={"question": "private-canary", "unexpected": "secret-canary"})
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid query request."}
    assert start(client, "Total profit")["status"] == "unsupported"
    data = start(client, "Top products")
    for _ in range(3):
        response = client.post("/queries/clarifications", json=reply_payload(data, "both"))
        assert response.status_code == 200
        data = response.json()
    assert data["status"] == "unresolved"
    assert data["intent"]["metric"] is None
    factory.assert_not_called()


def test_provider_unsupported_and_error_responses(api):
    client, _, _, provider = api
    provider.generate.return_value = GenerationResponse(
        status="unsupported", sql=None, interpretation="Fixture", assumptions=[],
    )
    assert start(client, "Orders placed")["status"] == "provider_unsupported"
    provider.generate.side_effect = ProviderError(ProviderFailure.QUOTA)
    response = client.post("/queries", json={"question": "Orders placed"})
    assert response.status_code == 502
    assert response.json() == {"detail": "Candidate generation failed."}


def test_concurrent_duplicate_reply_runs_provider_once(api):
    client, _, _, provider = api
    mock_candidate(provider, "SELECT product_id FROM public.products")
    pending = start(client, "Top products")
    payload = reply_payload(pending, "units_sold")
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(client.post, "/queries/clarifications", json=payload) for _ in range(2)]
        responses = [future.result(timeout=5) for future in futures]
    assert sorted(response.status_code for response in responses) == [200, 404]
    provider.generate.assert_called_once()


def test_openapi_lists_typed_routes(api):
    client, _, _, _ = api
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/queries", "/queries/clarifications", "/queries/reset"} <= paths.keys()
    model = paths["/queries"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert model["discriminator"]["propertyName"] == "status"


def test_multi_field_session_generates_only_after_last_answer(api):
    client, _, factory, provider = api
    mock_candidate(provider, "SELECT COUNT(*) FROM public.orders")
    data = start(client, "Top customers")
    assert data["status"] == "pending"
    session = data["session_id"]
    for answer in ("Total spending", "Last year", "Top 10"):
        assert data["session_id"] == session
        factory.assert_not_called()
        payload = reply_payload(data, answer)
        data = client.post("/queries/clarifications", json=payload).json()
        duplicate = client.post("/queries/clarifications", json=payload)
        assert duplicate.status_code == (409 if data["status"] == "pending" else 404)
    assert data["status"] == "candidate"
    provider.generate.assert_called_once()
    assert data["intent"]["metric"] == "customer_spend"
    assert data["intent"]["period"]["start"] == "2025-01-01"
    assert data["intent"]["ranking"]["limit"] == 10
    assert data["result"]["metadata"]["execution_status"] == "not_executed"


def test_next_field_keeps_original_expiration(api):
    client, now, factory, _ = api
    first = start(client, "Top customers")
    now[0] = 9.0
    period = client.post("/queries/clarifications", json=reply_payload(first, "completed_orders")).json()
    assert period["clarification"]["assessment"]["ambiguity"]["field"] == "period"
    now[0] = 10.0
    assert client.post("/queries/clarifications", json=reply_payload(period, "Last year")).status_code == 404
    factory.assert_not_called()


@pytest.mark.parametrize("answer", ["confirm", "decline"])
def test_ai_proposal_requires_review_before_generation(api, monkeypatch, answer):
    client, _, factory, provider = api
    question = "What was our turnover last month?"
    assert start(client, question)["status"] == "unsupported"
    extractor = Mock()
    extractor.extract_intent.return_value = IntentProposal(
        report="revenue", period="last month", grouping=None, limit=None, category=None,
    )
    monkeypatch.setitem(app.dependency_overrides, get_intent_factory, lambda: lambda: extractor)
    mock_candidate(provider, "SELECT COUNT(*) FROM public.orders")
    pending = start(client, question)
    assert pending["clarification"]["assessment"]["ambiguity"]["field"] == "confirmation"
    previous = reply_payload(pending, "wrong")
    retry = client.post("/queries/clarifications", json=previous).json()
    assert client.post("/queries/clarifications", json=previous).status_code == 409
    factory.assert_not_called()
    payload = reply_payload(retry, answer)
    result = client.post("/queries/clarifications", json=payload).json()
    assert client.post("/queries/clarifications", json=payload).status_code == 404
    extractor.extract_intent.assert_called_once()
    if answer == "decline":
        assert result["status"] == "unresolved" and result["reason"] == "declined"
        factory.assert_not_called()
    else:
        assert result["status"] == "candidate"
        provider.generate.assert_called_once()
        assert question not in provider.generate.call_args.args[0].question
        assert result["result"]["metadata"]["execution_status"] == "not_executed"


@pytest.mark.parametrize(("failure", "expected"), [
    (ProviderError(ProviderFailure.TIMEOUT), 502), (OSError("private-canary"), 503),
])
def test_intent_failure_never_reaches_generation(api, monkeypatch, failure, expected):
    client, _, factory, _ = api
    monkeypatch.setitem(app.dependency_overrides, get_intent_factory, lambda: Mock(side_effect=failure))
    response = client.post("/queries", json={"question": "Which items performed exceptionally?"})
    assert response.status_code == expected
    assert "private-canary" not in response.text
    factory.assert_not_called()


@pytest.mark.parametrize("dialogue", [False, True])
def test_local_execution_response(api, monkeypatch, dialogue):
    from decimal import Decimal
    from datetime import date
    from app.services.sql_executor import QueryResult

    client, _, _, provider = api
    mock_candidate(provider, "SELECT total_amount FROM public.orders")
    run = Mock(return_value=QueryResult(("month", "amount"), ((date(2025, 12, 1), Decimal("3.40")),), True))
    monkeypatch.setattr(app.state, "candidate_evaluator", run, raising=False)
    if dialogue:
        pending = start(client, "Best-selling products")
        run.assert_not_called()
        response = client.post("/queries/clarifications", json=reply_payload(pending, "Units sold"))
    else:
        response = client.post("/queries", json={"question": "Orders placed"})
    data = response.json()
    assert data["status"] == "executed"
    assert data["rows"] == [["2025-12-01", "3.40"]]
    assert data["columns"] == ["month", "amount"] and data["truncated"]
    run.assert_called_once()


def test_local_execution_revalidates_before_connection(api, monkeypatch):
    from functools import partial
    from app.services.sql_executor import evaluate_candidate

    client, _, _, provider = api
    mock_candidate(provider, "SELECT * FROM public.orders")
    monkeypatch.setattr(app.state, "candidate_evaluator", partial(evaluate_candidate, port=54321, password="fixture"),
                        raising=False)
    assert start(client, "Orders placed")["status"] == "rejected"


@pytest.mark.parametrize(("reason", "code"), [("timeout", 504), ("result_too_large", 422),
                                               ("unsafe_connection", 503), ("database_error", 503)])
def test_execution_errors(api, monkeypatch, reason, code):
    from app.services.sql_executor import ExecutionFailure, SQLExecutionError

    client, _, _, provider = api
    mock_candidate(provider, "SELECT order_id FROM public.orders")
    run = Mock(side_effect=SQLExecutionError(ExecutionFailure(reason)))
    monkeypatch.setattr(app.state, "candidate_evaluator", run, raising=False)
    response = client.post("/queries", json={"question": "Orders placed"})
    assert response.status_code == code and response.json() == {"detail": reason}


@pytest.mark.parametrize("valid", [True, False])
def test_results_launcher_checks_snapshot(monkeypatch, valid):
    from unittest.mock import MagicMock
    from scripts import serve_results as server

    monkeypatch.setenv("CLARIFYSQL_TEST_PORT", "54321")
    monkeypatch.setenv("CLARIFYSQL_TEST_APP_PASSWORD", "fixture")
    connect = MagicMock()
    monkeypatch.setattr(server.psycopg, "connect", connect)
    monkeypatch.setattr(server, "check_target", Mock())
    monkeypatch.setattr(server, "verify", Mock(return_value=server.SNAPSHOT if valid else "different"))
    monkeypatch.setattr(server, "get_llm_settings", Mock())
    launch = Mock()
    monkeypatch.setattr(server.uvicorn, "run", launch)
    args = ["--allow-live-gemini", "--allow-execution"]
    if valid:
        server.main(args)
        local_app = launch.call_args.args[0]
        assert local_app is not app
        assert launch.call_args.kwargs["host"] == "127.0.0.1"
        assert local_app.state.candidate_evaluator.func is server.evaluate_candidate
    else:
        with pytest.raises(SystemExit, match="verification failed"):
            server.main(args)
        launch.assert_not_called()
