
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Locate the project root directory
BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Centralized configuration for ClarifySQL."""

    # Application settings
    app_name: str
    app_env: Literal["development", "test", "production"]
    app_debug: bool

    # PostgreSQL settings
    db_host: str = Field(min_length=1)
    db_port: int = Field(ge=1, le=65535)
    db_name: str = Field(min_length=1)
    db_user: str = Field(min_length=1)
    db_password: SecretStr
    db_connect_timeout: int = Field(ge=2, le=60)

    # Environment configuration
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="forbid",
        hide_input_in_errors=True,
    )

    @field_validator("db_password")
    @classmethod
    def validate_db_password(cls, value: SecretStr) -> SecretStr:
        password = value.get_secret_value()

        if not password.strip():
            raise ValueError("Database password must not be empty.")

        if password == "replace_with_your_password":
            raise ValueError("Configure the database password in .env.")

        return value


def get_settings() -> Settings:
    """Load and return validated application settings."""
    return Settings()


class LLMSettings(BaseSettings):
    """Load only when Gemini is requested, independently of database settings."""

    llm_provider: Literal["gemini"] = "gemini"
    gemini_api_key: SecretStr = Field(exclude=True, repr=False)
    gemini_model: str = Field(
        default="gemini-3.1-flash-lite",
        max_length=100,
        pattern=r"^gemini-[a-z0-9]+([.-][a-z0-9]+)*$",
    )
    llm_timeout_seconds: int = Field(default=30, ge=1, le=120)
    llm_max_retries: int = Field(default=2, ge=0, le=3)
    llm_max_output_tokens: int = Field(default=2048, ge=1, le=8192)

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env.gemini",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="forbid",
        hide_input_in_errors=True,
        frozen=True,
    )

    @field_validator("gemini_api_key")
    @classmethod
    def validate_api_key(cls, value: SecretStr) -> SecretStr:
        key = value.get_secret_value()
        if not key or any(char.isspace() for char in key) or key.casefold() in {
            "replace_with_your_api_key", "replace_with_your_gemini_api_key",
            "your_api_key", "your_gemini_api_key", "changeme",
        }:
            raise ValueError("Configure a non-placeholder Gemini API key.")
        return value


class LLMConfigurationError(ValueError):
    """Safe configuration failure for callers outside the settings module."""


def get_llm_settings() -> LLMSettings:
    """Keep raw validation inputs and private file details out of caller errors."""
    try:
        return LLMSettings()
    except (ValidationError, OSError, UnicodeError):
        pass
    raise LLMConfigurationError(
        "Missing or invalid Gemini settings. Check the environment or .env.gemini."
    )
