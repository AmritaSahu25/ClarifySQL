"""Serve restricted reports from the local synthetic test database."""
import argparse
from functools import partial
import os

import psycopg
import uvicorn

from app.core.config import get_llm_settings
from app.llm.factory import create_provider
from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.query_routes import router
from app.services.query_sessions import QuerySessions
from app.services.sql_executor import evaluate_candidate
from app.services.sql_generator import SQLGenerator
from scripts.seed_db import check_target, verify, SNAPSHOT


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-live-gemini", required=True, action="store_true")
    parser.add_argument("--allow-execution", required=True, action="store_true")
    parser.add_argument("--render-database", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.render_database:
            from app.db.render_reader import connect_render_reader
            from app.services.sql_executor import evaluate_hosted_candidate
            connection = connect_render_reader()
            evaluator = partial(evaluate_hosted_candidate, reader=connect_render_reader)
        else:
            port = int(os.environ["CLARIFYSQL_TEST_PORT"])
            password = os.environ["CLARIFYSQL_TEST_APP_PASSWORD"]
            connection = psycopg.connect(host="127.0.0.1", hostaddr="127.0.0.1", port=port, user="clarifysql_app",
                             dbname="clarifysql_test", password=password, connect_timeout=5)
            evaluator = partial(evaluate_candidate, port=port, password=password)
        with connection as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            check_target(conn, "clarifysql" if args.render_database else "clarifysql_test", reading=True)
            if verify(conn) != SNAPSHOT:
                raise ValueError("Snapshot mismatch")
    except (KeyError, ValueError, psycopg.Error, RuntimeError):
        raise SystemExit("Synthetic reader configuration or snapshot verification failed.") from None
    settings = get_llm_settings().model_copy(update={"llm_max_retries": 0})

    def factory() -> SQLGenerator:
        return SQLGenerator(create_provider(settings), provider_name="gemini", model=settings.gemini_model)

    app = FastAPI(title="ClarifySQL local results")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    if args.render_database:
        from fastapi import Request
        from fastapi.responses import JSONResponse
        from app.services.request_limits import RequestLimits

        limits = RequestLimits()

        @app.middleware("http")
        async def limit_public_queries(request: Request, call_next):
            if request.method == "POST" and request.url.path in {"/queries", "/queries/clarifications"}:
                if not limits.admit(request.headers.get("X-ClarifySQL-Visitor", "anonymous")):
                    return JSONResponse({"detail": "Request limit reached."}, status_code=429)
            return await call_next(request)

    app.include_router(router)
    app.state.query_sessions = QuerySessions()
    app.state.candidate_factory = factory
    app.state.candidate_evaluator = evaluator
    uvicorn.run(app, host="127.0.0.1", port=8000, workers=1, access_log=False)


if __name__ == "__main__":
    main()
