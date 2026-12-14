"""Application metadata stays outside the model's response schema."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.llm.models import Contract, GenerationResponse

Identifier = Annotated[str, StringConstraints(
    max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
)]


class GenerationMetadata(Contract):
    """Supplied by the application from its configuration and versioned assets."""

    provider: Identifier
    model: Identifier
    schema_version: Identifier
    prompt_version: Identifier
    execution_status: Literal["not_executed"] = "not_executed"


class SQLGenerationResult(Contract):
    """For display or inspection only. No execution capability is provided."""

    response: GenerationResponse = Field(repr=False)
    metadata: GenerationMetadata
