
import sys

import psycopg
from pydantic import ValidationError

from app.db.connection import get_connection


def main() -> int:
    """Check PostgreSQL connectivity and report the result."""

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT current_database(), current_user, 1"
                )
                result = cursor.fetchone()

                if result is None or result[2] != 1:
                    print("[ERROR] Database verification failed.")
                    return 1

                database, username, _ = result

        print("[SUCCESS] PostgreSQL connection established.")
        print(f"Database: {database}")
        print(f"Connected as: {username}")
        print("Connection test: PASSED")

        return 0

    except ValidationError:
        print("[ERROR] Invalid application configuration.")
        print("Check your private .env file.")
        return 1

    except psycopg.Error:
        print("[ERROR] PostgreSQL connection or query failed.")
        print("Check database availability, credentials and permissions.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
