
from unittest.mock import Mock

import psycopg
import pytest
from fastapi.testclient import TestClient

import app.main as main_module


@pytest.fixture
def client():
    """Provide a FastAPI test client."""

    with TestClient(main_module.app) as test_client:
        yield test_client


@pytest.fixture
def unavailable_database(monkeypatch):
    """Simulate a database connection failure."""

    mock_connection = Mock(
        side_effect=psycopg.OperationalError(
            "Dummy internal database error"
        )
    )

    monkeypatch.setattr(
        main_module,
        "get_connection",
        mock_connection,
    )

    return mock_connection


def test_root_endpoint(client):
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {
        "name": "ClarifySQL",
        "version": "0.1.0",
        "message": "Welcome to ClarifySQL API",
    }


def test_health_endpoint(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
    }


def test_database_health_endpoint(client):
    response = client.get("/health/db")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "reachable",
    }


def test_nonexistent_endpoint(client):
    response = client.get("/nonexistent")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Not Found",
    }


def test_database_unavailable(client, unavailable_database):
    response = client.get("/health/db")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Database service unavailable.",
    }

    unavailable_database.assert_called_once()


def test_liveness_during_database_failure(
    client, unavailable_database
):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
    }

    unavailable_database.assert_not_called()


def test_database_health_with_invalid_configuration(
    client, monkeypatch
):
    monkeypatch.setenv(
        "DB_PASSWORD",
        "replace_with_your_password",
    )

    response = client.get("/health/db")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Database service unavailable.",
    }
