"""Application-owned metadata and candidate-only result invariants."""

import pytest
from pydantic import ValidationError

from app.schemas.sql_generation import GenerationMetadata, SQLGenerationResult


METADATA = {
    "provider": "gemini", "model": "gemini-3.1-flash-lite",
    "schema_version": "1.0", "prompt_version": "1.0",
}


@pytest.mark.parametrize("status,sql", [("candidate", "SELECT 1"), ("unsupported", None)])
def test_result_is_never_marked_executed(status, sql):
    result = SQLGenerationResult.model_validate({
        "metadata": METADATA,
        "response": {"status": status, "sql": sql, "interpretation": "Example.", "assumptions": []},
    })
    assert result.metadata.execution_status == "not_executed"
    assert SQLGenerationResult.model_validate_json(result.model_dump_json()) == result
    with pytest.raises(ValidationError):
        result.metadata.execution_status = "executed"


@pytest.mark.parametrize("change", [
    {"execution_status": "executed"}, {"provider": " "}, {"model": "bad/model"},
    {"schema_version": 1}, {"prompt_version": "v" * 101}, {"api_key": "forbidden"},
])
def test_invalid_metadata(change):
    with pytest.raises(ValidationError):
        GenerationMetadata.model_validate(METADATA | change)


def test_reject_result_without_metadata():
    with pytest.raises(ValidationError):
        SQLGenerationResult.model_validate({
            "response": {"status": "unsupported", "sql": None,
                         "interpretation": "No cost data.", "assumptions": []},
        })
