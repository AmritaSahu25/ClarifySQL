
import psycopg

from app.core.config import get_settings


def get_connection() -> psycopg.Connection:
    """Create and return a PostgreSQL database connection."""

    settings = get_settings()

    try:
        return psycopg.connect(
            host=settings.db_host,
            port=settings.db_port,
            dbname=settings.db_name,
            user=settings.db_user,
            password=settings.db_password.get_secret_value(),
            connect_timeout=settings.db_connect_timeout,
        )

    except psycopg.Error:
        # Do not propagate sensitive driver exception details.
        pass

    raise psycopg.OperationalError(
        "Unable to establish PostgreSQL connection. "
        "Check database availability and configuration."
    )
