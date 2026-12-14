"""Exercise the production CLI through the SDK against an in-memory HTTP endpoint."""
import json

import httpx2
import pytest

from app.core.config import LLMSettings
from app.db import schema_extractor
from app.llm import gemini
from scripts import generate_sql


@pytest.mark.parametrize("status,sql", [
    ("candidate", "SELECT 1; SELECT 2;"),
    ("unsupported", None),
])
def test_sdk_reply_only_reaches_display(monkeypatch, capsys, status, sql):
    def forbid_database(*args, **kwargs):
        pytest.fail("Snapshot generation attempted a PostgreSQL connection")

    monkeypatch.setattr(schema_extractor, "get_connection", forbid_database)
    monkeypatch.setattr("psycopg.connect", forbid_database)
    settings = LLMSettings(_env_file=None, gemini_api_key="offline-test-key",
                           llm_provider="gemini", gemini_model="gemini-test",
                           llm_max_retries=0, llm_timeout_seconds=5, llm_max_output_tokens=256)
    monkeypatch.setattr(generate_sql, "get_llm_settings", lambda: settings)
    question = "Show the analytical result."
    reply = dict(status=status, sql=sql, interpretation="Synthetic fixture.", assumptions=[])
    requests_seen = []

    def respond(request):
        payload = json.loads(request.content)
        assert question == payload["contents"][0]["parts"][0]["text"]
        assert "public.orders" in payload["systemInstruction"]["parts"][0]["text"]
        requests_seen.append(request.url.path)
        return httpx2.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(reply)}]},
        }]})

    sdk_client = gemini.genai.Client
    with httpx2.Client(transport=httpx2.MockTransport(respond), trust_env=False) as http:
        def local_client(**kwargs):
            kwargs["http_options"].httpx_client = http
            return sdk_client(**kwargs)

        monkeypatch.setattr(gemini.genai, "Client", local_client)
        assert generate_sql.main(["--question", question, "--allow-live-gemini"]) == 0

    output = capsys.readouterr()
    result = json.loads(output.out)
    assert len(requests_seen) == 1
    assert result["response"] == reply
    assert result["metadata"]["execution_status"] == "not_executed"
