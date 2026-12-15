"""Exercise Streamlit widgets against the local FastAPI contracts in process."""

from unittest.mock import Mock

import psycopg
import pytest
import requests
from fastapi.testclient import TestClient

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

from app.llm.models import IntentProposal
from app.main import app
from app.llm.exceptions import ProviderError, ProviderFailure
from app.query_routes import get_candidate_factory, get_intent_factory, get_query_sessions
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
            assert kwargs.pop("timeout") == (2, 150)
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
    "Rank products by weight", "Top 5 products in Mumbai",
    "How many orders were completed yesterday", "Rank products by units and revenue",
])
def test_unsupported_phrasing_does_not_generate(ui, monkeypatch, question):
    at, _, _ = ui
    factory = Mock(side_effect=AssertionError("Unexpected generation"))
    monkeypatch.setitem(app.dependency_overrides, get_candidate_factory, lambda: factory)
    at.run()
    ask(at, question)
    assert "outside" in at.warning[0].value
    assert not at.code and not at.radio
    factory.assert_not_called()


@pytest.mark.parametrize(("question", "metric", "pending"), [
    ("Which products sold best last month", "units_sold", True),
    ("Rank the top 5 products", "units_sold", True),
    ("How many orders were completed last year", "completed_orders", False),
    ("Rank products by units sold", "units_sold", False),
    ("Revenue by category", "category_revenue", False),
])
def test_extended_language_in_stock_ui(ui, question, metric, pending):
    at, _, _ = ui
    at.run()
    ask(at, question)
    if pending:
        assert at.session_state.result.status == "pending"
        pick_metric(at)
    assert at.session_state.result.status == "intent_ready"
    assert at.session_state.result.intent.metric.value == metric
    assert not at.code and not at.warning


def test_customer_dialogue_preserves_choices_across_forms(ui):
    at, _, _ = ui
    at.run()
    ask(at, "Show me the top customers")
    for label, choice in [("Ranking metric", "Total spending"), ("Reporting period", "Last year"),
                          ("Number of customers", "Top 10")]:
        assert at.radio[0].label == label
        assert at.radio[0].value is None
        at.radio[0].set_value(choice)
        button(at, "Submit clarification").click().run()
        assert not at.exception
    intent = at.session_state.result.intent
    assert intent.metric.value == "customer_spend"
    assert intent.period.start.isoformat() == "2025-01-01"
    assert intent.ranking.limit == 10
    assert not at.radio


def test_trend_grouping_and_mid_dialogue_reset(ui):
    at, stock, _ = ui
    at.run()
    ask(at, "Revenue trends last year")
    assert at.radio[0].label == "Group by"
    at.radio[0].set_value("Weekly")
    button(at, "Submit clarification").click().run()
    assert at.session_state.result.intent.dimension == "week"
    ask(at, "Sales trends")
    pick_metric(at)
    session = str(at.session_state.result.session_id)
    button(at, "Reset session").click().run()
    assert not at.radio and not at.exception
    assert stock.post("/queries/reset", json={"session_id": session}).status_code == 404


@pytest.mark.parametrize("accept", [True, False])
def test_review_ai_interpretation_in_ui(ui, monkeypatch, accept):
    at, _, _ = ui
    provider = Mock()
    provider.extract_intent.return_value = IntentProposal(
        report="revenue trends", period="last year", grouping=None, limit=None, category=None,
    )
    monkeypatch.setitem(app.dependency_overrides, get_intent_factory, lambda: lambda: provider)
    at.run()
    ask(at, "How did our turnover change last year?")
    assert at.radio[0].label == "Group by"
    at.radio[0].set_value("Monthly")
    button(at, "Submit clarification").click().run()
    assert at.radio[0].label == "Confirm interpretation"
    assert "Group by: Month" in [line.value for line in at.text]
    at.radio[0].set_value(at.radio[0].options[0 if accept else 1])
    button(at, "Submit clarification").click().run()
    assert not at.exception and not at.code
    if accept:
        assert at.session_state.result.status == "intent_ready"
    else:
        assert "discarded" in at.info[0].value
    provider.extract_intent.assert_called_once()


@pytest.mark.parametrize(("question", "columns", "rows", "truncated", "kind"), [
    ("Orders placed", ("count",), ((5000,),), False, "scalar"),
    ("Orders placed", ("count",), (), False, "empty"),
    ("Revenue by month", ("month", "revenue"), (("2025-12-01", "23.40"),), False, "line"),
    ("Top products", ("product_id", "product_name", "units"), ((1, "Speaker", 2),), True, "bar"),
])
def test_executed_reports(ui, monkeypatch, question, columns, rows, truncated, kind):
    from app.llm.models import GenerationResponse
    from app.services.sql_executor import QueryResult
    from app.services.sql_generator import SQLGenerator

    at, _, _ = ui
    provider = Mock()
    provider.generate.return_value = GenerationResponse(status="candidate", sql="SELECT order_id FROM public.orders",
                                                        interpretation="Fixture", assumptions=[])
    generator = SQLGenerator(provider, provider_name="mock", model="test")
    monkeypatch.setitem(app.dependency_overrides, get_candidate_factory, lambda: lambda: generator)
    evaluator = Mock(return_value=QueryResult(columns, rows, truncated))
    monkeypatch.setattr(app.state, "candidate_evaluator", evaluator, raising=False)
    at.run()
    ask(at, question)
    if kind == "bar":
        evaluator.assert_not_called()
        pick_metric(at)
    assert at.session_state.result.status == "executed"
    if kind == "scalar":
        assert at.metric[0].value == "5000"
    elif kind == "empty":
        assert "No rows matched" in at.info[0].value
    else:
        assert list(at.dataframe[0].value.columns) == list(columns)
        import json
        spec = json.loads(at.get("vega_lite_chart")[0].proto.spec)
        marks = [layer["mark"] for layer in spec.get("layer", [spec])]
        assert kind in [mark["type"] if isinstance(mark, dict) else mark for mark in marks]
    if truncated:
        assert "first 1 row" in at.warning[0].value
    button(at, "Reset session").click().run()
    assert not at.dataframe and not at.metric
    evaluator.assert_called_once()
