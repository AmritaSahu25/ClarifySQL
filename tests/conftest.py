"""Explicitly opt in to owner tests. Never inherit development connection details."""

import os

import psycopg
import pytest

from scripts.init_db import initialize


@pytest.fixture
def empty_db():
    if os.getenv("CLARIFYSQL_RUN_DB_TESTS") != "1":
        pytest.skip("Requires an isolated clarifysql_test owner connection")
    with psycopg.connect(
        host="127.0.0.1",
        port=int(os.environ["CLARIFYSQL_TEST_PORT"]),
        dbname="clarifysql_test",
        user="clarifysql_owner",
        password=os.environ["CLARIFYSQL_TEST_PASSWORD"],
        connect_timeout=5,
    ) as conn:
        with conn.transaction(force_rollback=True):
            if conn.execute("SELECT current_database(), current_user").fetchone() != (
                "clarifysql_test", "clarifysql_owner"
            ):
                pytest.fail("Unexpected test connection")
            yield conn


@pytest.fixture
def schema_db(empty_db):
    initialize(empty_db, "clarifysql_test")
    return empty_db
