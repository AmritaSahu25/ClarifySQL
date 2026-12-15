"""HTTP boundary for the local ClarifySQL frontend."""

from typing import Literal

import requests
from pydantic import TypeAdapter, ValidationError

from app.llm.models import Contract
from app.schemas.query_api import QueryResponse


class SampleTable(Contract):
    product_units: tuple[tuple[str, int], ...]


Sample = Literal["populated", "empty"]
QUERY_RESPONSE = TypeAdapter(QueryResponse)
TABLE_RESPONSE = TypeAdapter(SampleTable)
ERROR_MESSAGES = {
    404: "This clarification session has ended or expired. Start a new question.",
    409: "This clarification is out of date. Reset the session to start again.",
    422: "FastAPI could not accept the request. Check the question or reset the session.",
    502: "Intent extraction or candidate generation failed. Start a new question.",
    429: "The public demo request limit has been reached. Try again later.",
    504: "The query timed out. Try a narrower reporting period.",
    503: "The query service is temporarily unavailable.",
}


class APIError(Exception):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class QueryAPI:
    def __init__(self, *, demo: bool = False, visitor: str | None = None) -> None:
        self.visitor = visitor
        self.base_url = "http://127.0.0.1:8001" if demo else "http://127.0.0.1:8000"

    def _request(
        self, method: str, path: str, payload: dict[str, str] | None, expected: int
    ) -> bytes:
        try:
            with requests.Session() as session:
                session.trust_env = False
                if self.visitor:
                    session.headers["X-ClarifySQL-Visitor"] = self.visitor
                response = session.request(
                    method, self.base_url + path, json=payload,
                    timeout=(2, 150), allow_redirects=False,
                )
        except requests.RequestException:
            raise APIError("Could not confirm the request. Check that local FastAPI is running.") from None
        if response.status_code == 422:
            try:
                detail = response.json()
            except ValueError:
                detail = None
            if detail == {"detail": "result_too_large"}:
                raise APIError("The result exceeded the size limit. Narrow your question.", 422)
        if response.status_code != expected:
            raise APIError(
                ERROR_MESSAGES.get(response.status_code, "FastAPI returned an unexpected response."),
                response.status_code,
            )
        return response.content

    def _query(self, path: str, payload: dict[str, str]) -> QueryResponse:
        body = self._request("POST", path, payload, 200)
        try:
            return QUERY_RESPONSE.validate_json(body)
        except ValidationError:
            raise APIError("FastAPI returned an unreadable query response.") from None

    def start(self, question: str) -> QueryResponse:
        return self._query("/queries", {"question": question})

    def reply(self, session_id: str, question_id: str, answer: str) -> QueryResponse:
        return self._query("/queries/clarifications", {
            "session_id": session_id, "question_id": question_id, "answer": answer,
        })

    def reset(self, session_id: str) -> None:
        self._request("POST", "/queries/reset", {"session_id": session_id}, 204)

    def sample(self, sample: Sample) -> SampleTable:
        body = self._request("GET", f"/demo/tables/{sample}", None, 200)
        try:
            return TABLE_RESPONSE.validate_json(body)
        except ValidationError:
            raise APIError("FastAPI returned an unreadable sample table.") from None
