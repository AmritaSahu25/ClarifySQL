"""Offline configuration checks using synthetic secrets and temporary files only."""
import os

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import (
    LLMConfigurationError,
    LLMSettings,
    Settings,
    get_llm_settings,
)


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch, tmp_path):
    for key in list(os.environ):
        if key.lower() in LLMSettings.model_fields or key.lower() in Settings.model_fields:
            monkeypatch.delenv(key)
    path = tmp_path / ".env.gemini"
    monkeypatch.setitem(LLMSettings.model_config, "env_file", path)
    return path


def test_missing_key_is_only_required_for_gemini():
    with pytest.raises(LLMConfigurationError, match="Gemini settings"):
        get_llm_settings()
    settings = Settings(
        _env_file=None, app_name="ClarifySQL", app_env="test", app_debug=False,
        db_host="localhost", db_connect_timeout=5,
        db_port=5432, db_name="clarifysql_test", db_user="test", db_password="dummy",
    )
    assert "gemini_api_key" not in settings.model_dump()


def test_defaults_and_secret_exclusion(monkeypatch):
    secret = "dummy-private-test-value"
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    settings = get_llm_settings()
    assert settings.llm_provider == "gemini"
    assert settings.gemini_model == "gemini-3.1-flash-lite"
    assert settings.llm_timeout_seconds == 30
    assert settings.llm_max_retries == 2
    assert settings.llm_max_output_tokens == 2048
    assert isinstance(settings.gemini_api_key, SecretStr)
    assert settings.gemini_api_key.get_secret_value() == secret
    assert "gemini_api_key" not in settings.model_dump()
    for text in (str(settings), repr(settings), settings.model_dump_json(), str(settings.gemini_api_key)):
        assert secret not in text


@pytest.mark.parametrize("key", [
    "", "   ", "bad key", "dummy\n", "replace_with_your_api_key",
    "REPLACE_WITH_YOUR_GEMINI_API_KEY", "your_gemini_api_key", "changeme",
])
def test_invalid_key(key):
    with pytest.raises(ValidationError):
        LLMSettings(gemini_api_key=key)


@pytest.mark.parametrize("field,value", [
    ("llm_provider", "other"),
    ("gemini_model", ""), ("gemini_model", "other-model"),
    ("gemini_model", "gemini-../path"), ("gemini_model", "gemini-3 flash"),
    ("gemini_model", "gemini-" + "x" * 94),
    ("llm_timeout_seconds", 0), ("llm_timeout_seconds", 121),
    ("llm_max_retries", -1), ("llm_max_retries", 4),
    ("llm_max_output_tokens", 0), ("llm_max_output_tokens", 8193),
])
def test_bounds(field, value):
    with pytest.raises(ValidationError):
        LLMSettings(gemini_api_key="dummy", **{field: value})


def test_file_and_environment_precedence(isolated_environment, monkeypatch):
    isolated_environment.write_text(
        "GEMINI_API_KEY=file-value\nGEMINI_MODEL=gemini-test-1\n"
        "LLM_TIMEOUT_SECONDS=120\nLLM_MAX_RETRIES=0\nLLM_MAX_OUTPUT_TOKENS=8192\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GEMINI_API_KEY", "environment-value")
    settings = get_llm_settings()
    assert settings.gemini_api_key.get_secret_value() == "environment-value"
    assert settings.gemini_model == "gemini-test-1"
    assert settings.llm_timeout_seconds == 120
    assert settings.llm_max_retries == 0
    assert settings.llm_max_output_tokens == 8192


def test_loader_hides_invalid_file_details(isolated_environment):
    isolated_environment.write_text(
        "GEMINI_API_KEY=private-test-value\nDB_PASSWORD=other-private-value\n",
        encoding="utf-8",
    )
    with pytest.raises(LLMConfigurationError) as exc:
        get_llm_settings()
    assert "private" not in str(exc.value)
    assert exc.value.__context__ is None


def test_sdk_configuration_offline():
    from google import genai
    from google.genai import types

    assert callable(genai.Client)
    assert types.HttpOptions(timeout=30000).timeout == 30000
    assert types.GenerateContentConfig(max_output_tokens=2048).max_output_tokens == 2048
