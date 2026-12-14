# Phase 3 final audit

14 December 2026 · Baseline Text-to-SQL complete

The Python service and CLI build a versioned PostgreSQL prompt, request structured output from Gemini and return a candidate or unsupported result with application-owned metadata. The default context is the approved schema v1.0 snapshot. Prompt v1.0 contains curated business rules. Benchmark SQL, expected answers and business rows stay outside the system prompt. See the [integration guide](LLM_INTEGRATION.md) and [prompt design](PROMPT_DESIGN.md).

## Live smoke findings

Phase 3.6 sent five approved requests to gemini-3.1-flash-lite using the pinned google-genai 3.9.0 SDK, snapshot context, zero retries and a 2,048-token output cap. All five returned valid structured responses. The following judgments come from reading the SQL and comparing its logic with the [glossary](BUSINESS_GLOSSARY.md) and [reference reports](REFERENCE_QUERIES.md).

| Question | Outcome | Manual review |
|---|---|---|
| Registered customers | Candidate | COUNT(*) over public.customers matches the requested count. |
| Products never sold | Candidate | The row-level left-join filter can include a product that has both a completed and an unfulfilled order. Multiple unfulfilled lines can also duplicate output. The exclusion needs to operate at product level. |
| Last month's revenue | Candidate | The half-open December 2025 interval uses the correct +05:30 offset. The query omits the matching successful payment and returns null for an empty period instead of zero. |
| Best-selling products | Candidate | Chose units sold and recorded the assumption. Grouping and tie order were consistent. The query omitted the matching successful payment. |
| Total profit | Unsupported | Correctly returned null SQL because approved data contains no product costs. |

This is a small qualitative smoke test. It verifies connectivity and response handling. Semantic errors remain in the baseline and provide evidence for future comparison. Authenticated live behavior was checked during Phase 3.6. Phase 3.7 ran zero live Gemini requests. Generated SQL executions across both milestones numbered zero.

## Final regression evidence

- Phase 3.6 ran 117 Phase 3 cases under a socket audit guard with zero blocked attempts. The end-to-end test used an in-memory SDK transport and guarded PostgreSQL connections.
- The Phase 3.7 default suite passed 169 tests with 59 opt-in PostgreSQL cases skipped in 4.43 seconds. Those cases require the staged fixtures from the [Phase 2 audit](PHASE_2_AUDIT.md#test-sequence).
- pip check found no broken requirements. The public environment template's trailing whitespace was removed and the tracked diff passed git diff --check.

From the repository root, inspect CLI usage offline and repeat the default checks.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.generate_sql --help
.\.venv\Scripts\python.exe -B -m pip check
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q --tb=short
git diff --check
```

The audit covers the current working tree. New implementation files remain untracked and the existing commit lacks the complete baseline. Structured validation covers response shape. SQL correctness and safe execution require later verification. Phase 4 starts only after review and approval.
