
import psycopg
from fastapi import FastAPI, HTTPException, status
from pydantic import ValidationError

from app.db.connection import get_connection
from app.query_routes import router as query_router
from app.services.query_sessions import QuerySessions


app = FastAPI(
    title="ClarifySQL",
    description="Text-to-SQL with a Clarification Engine",
    version="0.1.0",
)


app.state.query_sessions = QuerySessions()
app.state.candidate_factory = None
app.state.intent_factory = None
app.include_router(query_router)


@app.get("/", tags=["General"])
def root() -> dict[str, str]:
    """Return basic application information."""

    return {
        "name": app.title,
        "version": app.version,
        "message": "Welcome to ClarifySQL API",
    }


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    """Check whether the application is running."""

    return {
        "status": "ok",
    }


@app.get("/health/db", tags=["Health"])
def database_health_check() -> dict[str, str]:
    """Check whether PostgreSQL is reachable."""

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1")
                result = cursor.fetchone()

        if result != (1,):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database verification failed.",
            )

        return {
            "status": "ok",
            "database": "reachable",
        }

    except (psycopg.Error, ValidationError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service unavailable.",
        ) from None
