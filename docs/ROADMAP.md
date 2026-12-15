# ClarifySQL roadmap

The phase sequence is approved. Each phase depends on approval to start. Test each change throughout development. Phase 9 expands that coverage.

## Phase 0 — Prerequisites and project understanding

- **Objective** Define the ambiguity problem and what improvement means.
- **Dependencies** Project goals and development constraints.
- **Deliverables** Problem statement, example questions, stack, workflow and evaluation plan.
- **Acceptance** Explain two plausible meanings of “best-selling” and how a baseline comparison would distinguish them.

## Phase 1 — Environment and project setup

- **Objective** Establish a reproducible Python backend with restricted PostgreSQL access.
- **Dependencies** Phase 0, Windows PowerShell, Python, Git and PostgreSQL.
- **Deliverables** Virtual environment, dependency pins, validated settings, connection helper, health API, diagnostic script, tests and setup guide.
- **Acceptance** Dependency checks and the full suite pass with database access. Verify the expected role and database, connection cleanup, safe failures and Git exclusions.

## Phase 2 — Database development

**Completed 14 December 2026** · [Final verification record](PHASE_2_AUDIT.md) · Isolated PostgreSQL only. Development deployment is a separate decision.

- **Objective** Model e-commerce analytics using reproducible synthetic data.
- **Dependencies** Phase 1, agreed relationships and business definitions, and a separate schema owner or loader.
- **Deliverables** Entity relationship diagram, versioned schema SQL, constraints, seeded Faker generator, data dictionary, read grants, integrity tests, metric glossary, approved metadata extraction and 20 reference SQL reports.
- **Acceptance** Reproduce a dataset in an isolated empty database. Verify keys, valid relationships, totals and dates. Demonstrate different rankings by units and revenue. Confirm runtime read privileges and absence of write or creation privileges.

## Phase 3 — LLM integration and baseline Text-to-SQL

Completed. See the [final audit and live findings](PHASE_3_AUDIT.md).

- **Objective** Generate a direct PostgreSQL candidate without clarification.
- **Dependencies** Phase 2 schema metadata, provider configuration and safe prompt inputs.
- **Deliverables** Provider interface, Gemini free-tier adapter, Pydantic response models, baseline prompt and mocked tests. Groq is optional.
- **Acceptance** Representative questions yield structured candidates. Invalid responses, timeouts and quota failures are handled. No candidate reaches PostgreSQL.

## Phase 4 — Clarification Engine

Completed offline. See the [dialogue tests](../tests/test_clarification.py).

- **Objective** Identify ambiguity and recover the intended metric, filters and grouping.
- **Dependencies** Phase 3, glossary and labeled examples.
- **Deliverables** Intent model, ambiguity detector, targeted prompts, answer merger and dialogue tests.
- **Acceptance** Clear examples proceed directly. Ambiguous examples request missing information and preserve previous answers. Unresolved examples stop safely. Generated SQL remains unexecuted.

### Phase 4.1 language expansion

Verified offline with [additional intent tests](../tests/test_intent_analyzer.py) and [the original paired cases](BENCHMARK.md). Supports more ranking and count phrasings, category grouping, average order value, cancellations and repeat customers. See Phase 4.2 for multi-field clarification.

### Phase 4.2 multi-field clarification

Verified locally through the [dialogue](../tests/test_clarification.py), [API](../tests/test_query_api.py) and [Streamlit](../tests/test_streamlit_frontend.py). Customer rankings and sales trends preserve choices across prompts and skip supplied details. [Examples](STREAMLIT.md#multi-step-clarification) cover scope and limitations.

### Phase 4.3 AI-assisted intent extraction

Verified [the optional fallback](LLM_INTEGRATION.md#phase-43-intent-extraction) offline with the SDK using an in-memory transport. Known questions stay local. Model proposals require confirmation. Live interpretation quality remains unmeasured.

## Phase 5 — SQL validation and security hardening

Phase 5 closed for isolated evaluation after [Phase 5.13](BENCHMARK.md#phase-513-paired-pilot). The public API remains limited to candidate inspection. Further accuracy studies belong to evaluation.

Phase 5.1 verified all 20 reference reports against the expanded policy offline. Phase 5.2 added bounded fetching and a result budget. Phase 5.3 verified the restricted executor on empty and seeded PostgreSQL 19 databases with reviewed fixtures. Phase 5.4 connected both candidate formats to the internal evaluator in offline tests. Phase 5.5 verified both metadata variants with reviewed SQL on isolated PostgreSQL 19. See the [validation tests](../tests/test_sql_validation.py).

- **Objective** Establish the safety boundary for both generation paths.
- **Dependencies** Phase 2 grants and Phase 3–4 candidate formats.
- **Deliverables** SQLGlot validation policy, restricted executor, transaction and result limits, rejection reasons and safety tests.
- **Acceptance** Verify allowed reads, denied writes, disallowed objects, multiple statements, timeouts and row limits with reviewed fixtures first. Confirm failures prevent execution. Only then permit validated generated queries through this boundary.

## Phase 6 — Session management and FastAPI

FastAPI supports candidate inspection and opt-in restricted execution on the verified local synthetic snapshot. The direct and clarification routes share a typed table response. See the [query API guide](QUERY_API.md#local-execution-mode).

- **Objective** Expose multi-turn querying through the existing API.
- **Dependencies** Phases 4–5 and an agreed session lifecycle.
- **Deliverables** Typed question, clarification and result contracts, session store, expiry handling and API tests.
- **Acceptance** Independent sessions cannot mix answers. Expired or invalid replies fail safely. Existing health endpoints still pass.

## Phase 7 — Streamlit frontend development

The local frontend displays Phase 6 execution results, scalar metrics, tables and charts. In-process UI tests cover direct answers, clarification, empty results and truncation. See [local query results](STREAMLIT.md#local-query-results).

- **Objective** Make the entire workflow usable interactively.
- **Dependencies** Phase 6 API contracts.
- **Deliverables** Question input, clarification controls, resolved intent, result table, error states and session reset.
- **Acceptance** Demonstrate a direct answer, a clarification, an empty result and a rejected query without exposing credentials or bypassing FastAPI.

## Phase 8 — Benchmarking and performance evaluation

[Offline comparison](BENCHMARK.md) and [Phase 5.6 scoring](BENCHMARK.md#phase-56-offline-scoring) implemented. [Phase 5.7](BENCHMARK.md#phase-57-revised-benchmark) verified both answer sets offline. Phase 5.8 verified both evaluator limits on PostgreSQL 19. [Phase 5.9](BENCHMARK.md#phase-59-live-pilot) measured five pairs. [Phase 5.10](BENCHMARK.md#phase-510-offline-prompt-revision) aligned both prompt layouts offline. [Phase 5.11](BENCHMARK.md#phase-511-paired-rerun) repeated the five pairs with both modes matching 2/5. [Phase 5.12](BENCHMARK.md#phase-512-offline-compatibility) verified bounded CTE and null checks offline and revised sales ranking guidance. The [full Phase 8 paired evaluation](BENCHMARK.md#phase-8-live-results) matched 48/100 baseline and 79/100 assisted.

- **Objective** Measure the benefit and cost of clarification.
- **Dependencies** Stable generation paths, safe executor, frozen dataset and reviewed reference answers.
- **Deliverables** Approximately 100 labeled questions, repeatable paired runner, metrics, error analysis and comparison report.
- **Acceptance** Run both modes under identical controls. Publish counts, denominators, latency, failures and all [evaluation metrics](ARCHITECTURE.md#evaluation). Explain regressions as well as improvements.

## Phase 9 — Testing and reliability

[Offline reliability checks](../README.md#reproduce-offline) complete.

- **Objective** Strengthen reliability across component boundaries.
- **Dependencies** Integrated application and benchmark failure cases.
- **Deliverables** Regression, edge-case, integration and end-to-end suites with isolated fixtures.
- **Acceptance** Document repeatable test commands and results. Exercise database outages, provider failures, unsafe candidates, session isolation and ambiguous follow-ups without modifying development data.

## Phase 10 — Documentation, GitHub and deployment

[Local preparation](RELEASE.md) complete. See the [offline verification procedure](../README.md#reproduce-offline).

- **Objective** Deliver a reproducible, portfolio-ready application.
- **Dependencies** Phase 9 verification, deployment choice and explicit approval for publication.
- **Deliverables** Setup guide, architecture diagrams, benchmark report, interactive demo, GitHub repository and deployment instructions.
- **Acceptance** Verify setup from a clean checkout, demonstrate both modes and safe rejection, and reproduce reported metrics. Check secret exclusions before approved publication and verify the deployed demo.
