import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.db import schema_extractor
from app.llm.exceptions import ProviderError, ProviderFailure
from app.llm.models import GenerationResponse
from app.services.sql_generator import SQLGenerator
from scripts import generate_sql as cli


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(schema_extractor, "get_connection", Mock(side_effect=AssertionError))
    fake = Mock()
    monkeypatch.setattr(cli, "create_provider", lambda settings: fake)
    monkeypatch.setattr(cli, "get_llm_settings", lambda: SimpleNamespace(llm_provider="mock", gemini_model="test"))
    return fake


@pytest.mark.parametrize("status,sql", [("candidate", "SELECT 1"), ("unsupported", None)])
def test_cli_pipeline(provider, capsys, status, sql):
    provider.generate.return_value = GenerationResponse(status=status, sql=sql, interpretation="Example",
                                                        assumptions=["Rank by units"] if sql else [])
    assert cli.main(["--question", "Best selling?", "--allow-live-gemini"]) == 0
    request, = provider.generate.call_args.args
    assert request.question == "Best selling?" and "public.order_items" in request.system_instruction
    result = json.loads(capsys.readouterr().out)
    assert result["response"] == provider.generate.return_value.model_dump(mode="json")
    assert result["metadata"] == dict(provider="mock", model="test", schema_version="1.0",
                                      prompt_version="2.1", execution_status="not_executed")


def test_bad_question(provider):
    with pytest.raises(ValidationError):
        SQLGenerator(provider, provider_name="mock", model="test").generate(" ")
    provider.generate.assert_not_called()


def test_live_schema_failure(provider, monkeypatch, capsys):
    monkeypatch.setattr(schema_extractor, "extract_schema", Mock(side_effect=schema_extractor.SchemaExtractionError()))
    assert cli.main(["--question", "Count?", "--allow-live-gemini", "--schema-source", "live"]) == 1
    provider.generate.assert_not_called()
    assert not capsys.readouterr().out


def test_provider_error(provider, capsys):
    provider.generate.side_effect = ProviderError(ProviderFailure.QUOTA)
    assert cli.main(["--question", "Count?", "--allow-live-gemini"]) == 1
    output = capsys.readouterr()
    assert not output.out and "quota" in output.err


def test_cli_requires_live_opt_in(provider):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--question", "Count?"])
    assert exc.value.code == 2
    provider.generate.assert_not_called()
