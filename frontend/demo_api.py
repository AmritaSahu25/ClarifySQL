"""Loopback-only demo app with deterministic fixtures for Phase 7."""

from fastapi import FastAPI, Response

from app.llm.models import GenerationResponse
from app.query_routes import router
from app.schemas.intent import ClearIntent, Metric
from app.schemas.sql_generation import GenerationMetadata, SQLGenerationResult
from app.services.query_sessions import QuerySessions
from frontend.api import Sample, SampleTable


class FixtureGenerator:
    def generate_assisted(self, state: ClearIntent) -> SQLGenerationResult:
        sql = "SELECT COUNT(*) FROM public.orders"
        if state.intent.metric == Metric.REVENUE:
            sql = "SELECT 1; SELECT 2"
        return SQLGenerationResult(
            response=GenerationResponse(
                status="candidate", sql=sql, interpretation="Fixed demo candidate", assumptions=[],
            ),
            metadata=GenerationMetadata(
                provider="fixture", model="fixed", schema_version="v1", prompt_version="demo",
            ),
        )


app = FastAPI(title="ClarifySQL offline demo")
app.state.query_sessions = QuerySessions()
app.state.candidate_factory = FixtureGenerator
app.include_router(router)


@app.get("/demo/tables/{sample}")
def sample_table(sample: Sample, response: Response) -> SampleTable:
    response.headers["Cache-Control"] = "no-store"
    rows = (("Desk lamp", 12), ("USB hub", 7)) if sample == "populated" else ()
    return SampleTable(product_units=rows)
