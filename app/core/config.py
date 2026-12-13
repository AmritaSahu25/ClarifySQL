
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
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
