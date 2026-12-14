"""Drive the production query API with fake providers and a controlled clock."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.db import schema_extractor
from app.llm.exceptions import ProviderError, ProviderFailure
from app.llm.models import GenerationResponse
from app.main import app
from app.query_routes import get_candidate_factory, get_query_sessions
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
