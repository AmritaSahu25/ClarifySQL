"""Exercise Streamlit widgets against the local FastAPI contracts in process."""

from unittest.mock import Mock

import psycopg
import pytest
import requests
from fastapi.testclient import TestClient

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

from app.main import app
from app.llm.exceptions import ProviderError, ProviderFailure
from app.query_routes import get_candidate_factory, get_query_sessions
from app.services.query_sessions import QuerySessions
from frontend.demo_api import app as demo_app


@pytest.fixture
def ui(monkeypatch):
    forbidden = Mock(side_effect=AssertionError("Unexpected external connection"))
    monkeypatch.setattr("psycopg.connect", forbidden)
    monkeypatch.setattr("socket.create_connection", forbidden)
    now = [0.0]
    sessions = QuerySessions(ttl=10, clock=lambda: now[0])
    monkeypatch.setitem(app.dependency_overrides, get_query_sessions, lambda: sessions)
    monkeypatch.setitem(demo_app.dependency_overrides, get_query_sessions, lambda: sessions)
    monkeypatch.delenv("CLARIFYSQL_DEMO", raising=False)

    with TestClient(app) as stock, TestClient(demo_app) as demo:
        clients = {"127.0.0.1:8000": stock, "127.0.0.1:8001": demo}

        def request(session, method, url, **kwargs):
            _, endpoint = url.split("://", 1)
            host, path = endpoint.split("/", 1)
            assert session.trust_env is False
            assert kwargs.pop("allow_redirects") is False
            assert kwargs.pop("timeout") == (2, 30)
            return clients[host].request(method, "/" + path, **kwargs)

        monkeypatch.setattr(requests.Session, "request", request)
        yield AppTest.from_file("../frontend/streamlit_app.py", default_timeout=10), stock, now
    forbidden.assert_not_called()


def button(at, label):
    return next(widget for widget in at.button if widget.label == label)


def ask(at, question):
    at.text_area[0].set_value(question)
    button(at, "Submit question").click().run()
    assert not at.exception


def pick_metric(at):
    at.radio[0].set_value(at.radio[0].options[0])
    button(at, "Submit clarification").click().run()
    assert not at.exception


def test_direct_question_and_clarification_preserve_scope(ui):
    at, _, _ = ui
    at.run()
    ask(at, "Revenue by month")
    assert "Metric: Revenue" in [element.value for element in at.text]
    ask(at, 'Top 3 product ranks last month in category "Home Audio"')
    pick_metric(at)
    values = [element.value for element in at.text]
    assert "Category: Home Audio" in values
    assert any("2025-12-01 to 2026-01-01" in value for value in values)
    assert any("Top 3 ranks" in value for value in values)


def test_reset_and_expiry(ui):
    at, stock, now = ui
    at.run()
    ask(at, "Top products last month")
    pending = at.session_state.result
    button(at, "Reset session").click().run()
    assert stock.post("/queries/reset", json={"session_id": str(pending.session_id)}).status_code == 404
    assert at.text_area[0].value == ""
    ask(at, "Top products last month")
    now[0] = 10.0
    pick_metric(at)
    assert "expired" in at.error[0].value
    ask(at, "Revenue by month")
    assert not at.error


def test_stale_reply_and_transport_failure(ui, monkeypatch):
    at, stock, _ = ui
    at.run()
    ask(at, "Top products last month")
    pending = at.session_state.result
    response = stock.post("/queries/clarifications", json={
        "session_id": str(pending.session_id),
        "question_id": str(pending.clarification.question.id),
        "answer": "incorrect choice",
    })
    assert response.json()["status"] == "pending"
    pick_metric(at)
    assert "out of date" in at.error[0].value
    assert not at.radio
    button(at, "Reset session").click().run()
    monkeypatch.setattr(requests.Session, "request", Mock(side_effect=requests.Timeout("private detail")))
    ask(at, "Revenue by month")
    assert "Could not confirm" in at.error[0].value
    assert "private detail" not in at.error[0].value


def test_fixture_tables_candidate_and_rejection(ui, monkeypatch):
    at, _, _ = ui
    monkeypatch.setenv("CLARIFYSQL_DEMO", "1")
    at.run()
    assert len(at.dataframe[0].value) == 2
    at.radio[0].set_value("empty").run()
    assert at.dataframe[0].value.empty
    assert "No rows" in at.info[0].value
    ask(at, "Orders placed")
    assert "SELECT COUNT(*) FROM public.orders" == at.code[0].value
    assert any(element.value == "Not executed" for element in at.caption)
    ask(at, "Revenue by month")
    assert "rejected by policy" in at.warning[0].value
    assert not at.code


@pytest.mark.parametrize("failure, message", [
    (ProviderError(ProviderFailure.TIMEOUT), "generation failed"),
    (OSError("private detail"), "temporarily unavailable"),
])
def test_terminal_failure_releases_prompt(ui, monkeypatch, failure, message):
    at, stock, _ = ui
    generator = Mock()
    generator.generate_assisted.side_effect = failure
    monkeypatch.setitem(app.dependency_overrides, get_candidate_factory, lambda: lambda: generator)
    at.run()
    ask(at, "Top products last month")
    session = str(at.session_state.result.session_id)
    pick_metric(at)
    assert message in at.error[0].value
    assert "private detail" not in at.error[0].value
    assert not at.radio and not at.code
    assert stock.post("/queries/reset", json={"session_id": session}).status_code == 404
    monkeypatch.delitem(app.dependency_overrides, get_candidate_factory)
    ask(at, "Revenue by month")
    assert not at.error
    generator.generate_assisted.assert_called_once()


def test_blank_submission_clears_previous_candidate(ui, monkeypatch):
    at, _, _ = ui
    monkeypatch.setenv("CLARIFYSQL_DEMO", "1")
    at.run()
    ask(at, "Orders placed")
    assert at.code
    ask(at, "   ")
    assert "Enter a question" in at.error[0].value
    assert not at.code
    assert "Resolved intent" not in [heading.value for heading in at.subheader]


def test_two_users_during_database_outage(ui, monkeypatch):
    first, stock, _ = ui
    outage = Mock(side_effect=psycopg.OperationalError("private detail"))
    monkeypatch.setattr("app.main.get_connection", outage)
    second = AppTest.from_file("../frontend/streamlit_app.py", default_timeout=10).run()
    first.run()
    ask(first, 'Top products last month in category "Home Audio"')
    ask(second, 'Top products last year in category "Computers"')
    assert first.session_state.result.session_id != second.session_state.result.session_id
    health = stock.get("/health/db")
    assert health.status_code == 503 and "private detail" not in health.text
    assert stock.get("/health").status_code == 200
    button(first, "Reset session").click().run()
    pick_metric(second)
    assert second.session_state.result.intent.filters.category == "Computers"
    assert second.session_state.result.intent.period.start.isoformat() == "2025-01-01"
    outage.assert_called_once()


@pytest.mark.parametrize("question", [
    "Which products sold best last month", "Rank the top 5 products",
    "How many orders were completed last year", "Rank products by units sold",
])
def test_unsupported_benchmark_phrasing_does_not_generate(ui, monkeypatch, question):
    at, _, _ = ui
    factory = Mock(side_effect=AssertionError("Unexpected generation"))
    monkeypatch.setitem(app.dependency_overrides, get_candidate_factory, lambda: factory)
    at.run()
    ask(at, question)
    assert "outside" in at.warning[0].value
    assert not at.code and not at.radio
    factory.assert_not_called()
