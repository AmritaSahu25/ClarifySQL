
import os

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings


@pytest.fixture
def valid_settings():
    """Provide valid dummy configuration for testing."""

    return {
        "app_name": "ClarifySQL",
        "app_env": "development",
        "app_debug": False,
        "db_host": "localhost",
        "db_port": 5432,
        "db_name": "clarifysql_test",
        "db_user": "test_user",
        "db_password": "dummy_test_password",
        "db_connect_timeout": 5,
    }


def test_valid_configuration(valid_settings):
    settings = Settings(_env_file=None, **valid_settings)

    assert settings.app_name == "ClarifySQL"
    assert settings.app_env == "development"
    assert settings.app_debug is False
    assert settings.db_host == "localhost"
    assert settings.db_port == 5432
    assert settings.db_name == "clarifysql_test"
    assert settings.db_user == "test_user"
    assert settings.db_connect_timeout == 5


def test_password_is_masked(valid_settings):
    settings = Settings(_env_file=None, **valid_settings)

    assert isinstance(settings.db_password, SecretStr)

    assert settings.db_password.get_secret_value() == (
        "dummy_test_password"
    )

    assert "dummy_test_password" not in str(settings)
    assert "dummy_test_password" not in repr(settings)
    assert str(settings.db_password) == "**********"


@pytest.mark.parametrize("invalid_port", [0, -1, 65536, "abc"])
def test_invalid_database_port(valid_settings, invalid_port):
    valid_settings["db_port"] = invalid_port

    with pytest.raises(ValidationError):
        Settings(_env_file=None, **valid_settings)


@pytest.mark.parametrize(
    "invalid_password",
    ["", "   ", "replace_with_your_password"],
)
def test_invalid_database_password(valid_settings, invalid_password):
    valid_settings["db_password"] = invalid_password

    with pytest.raises(ValidationError):
        Settings(_env_file=None, **valid_settings)


def test_invalid_application_environment(valid_settings):
    valid_settings["app_env"] = "invalid_environment"

    with pytest.raises(ValidationError):
        Settings(_env_file=None, **valid_settings)


@pytest.mark.parametrize("invalid_timeout", [0, 1, 61])
def test_invalid_connection_timeout(valid_settings, invalid_timeout):
    valid_settings["db_connect_timeout"] = invalid_timeout

    with pytest.raises(ValidationError):
        Settings(_env_file=None, **valid_settings)


def test_load_settings_from_env_file(
    valid_settings, tmp_path, monkeypatch
):
    # Remove conflicting environment variables temporarily.
    field_names = set(valid_settings)

    for key in list(os.environ):
        if key.lower() in field_names:
            monkeypatch.delenv(key, raising=False)

    # Create an isolated temporary environment file.
    env_file = tmp_path / ".env"

    env_content = "\n".join(
        f"{key.upper()}={value}"
        for key, value in valid_settings.items()
    )

    env_file.write_text(env_content, encoding="utf-8")

    settings = Settings(_env_file=env_file)

    assert settings.app_name == "ClarifySQL"
    assert settings.db_port == 5432
    assert isinstance(settings.db_port, int)
    assert settings.app_debug is False
    assert settings.db_connect_timeout == 5
    assert isinstance(settings.db_password, SecretStr)


def test_environment_variable_override(
    valid_settings, tmp_path, monkeypatch
):
    field_names = set(valid_settings)

    for key in list(os.environ):
        if key.lower() in field_names:
            monkeypatch.delenv(key, raising=False)

    env_file = tmp_path / ".env"

    env_content = "\n".join(
        f"{key.upper()}={value}"
        for key, value in valid_settings.items()
    )

    env_file.write_text(env_content, encoding="utf-8")

    monkeypatch.setenv("DB_PORT", "5433")

    settings = Settings(_env_file=env_file)

    assert settings.db_port == 5433
