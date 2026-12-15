# ClarifySQL architecture

**Target** A portfolio-ready e-commerce analytics application with an interactive frontend, secure query execution, automated tests, documented comparative evaluation and reproducible setup.

## Current request flow

```mermaid
flowchart TD
    UI[Streamlit] --> API[FastAPI query routes]
    API --> A[Analyze intent]
    A -->|Ambiguous| P[Pending session]
    P -->|Prompt and matching reply| API
    A -->|Unsupported or disabled fallback| U[Explain limitation]
    A -->|Unrecognized and enabled| F[Gemini intent proposal]
    F --> R[Check scope and apply local rules]
    R -->|Unsupported| U
    R -->|Clarify and confirm| P
    A -->|Clear or resolved| C{Provider supplied?}
    C -->|Stock server| I[Return intent]
    C -->|Fixture demo| G[Fixed candidate]
    G --> V[SQLGlot policy]
    V --> D[Display candidate or rejection]
    UI -->|Demo only| T[Independent synthetic table endpoint]
```

The [analyzer](../app/services/intent_analyzer.py) applies a bounded grammar and the [glossary](BUSINESS_GLOSSARY.md). A ranking can lack a metric while already specifying a time window, category and limit. The [dialogue](../app/services/clarification.py) asks only for unresolved fields. Customer rankings can require a metric, period and limit. Trends can require a metric, period and day, week or month grouping. These workflows ask for a missing period and offer all history explicitly. Existing product rankings retain the glossary defaults of full history and no limit. A valid response updates one field and advances the same session. Three invalid answers on one field end the exchange. Stale prompt IDs do not consume a turn.

The [optional interpretation flow](LLM_INTEGRATION.md#phase-43-intent-extraction) requires explicit review of model proposals. It shares the session lifecycle and never sends follow-up replies to the intent extractor.

The [stock app](../app/main.py) has no candidate factory. The [demo](../frontend/demo_api.py) supplies a fixed generator, including a multi-statement rejection example. Neither route executes candidates. A demo table request selects populated or empty rows independently of question state.

## Offline comparison

```mermaid
flowchart LR
    Q[Same question] --> B[Baseline prompt]
    Q --> A[Analyze and clarify]
    A -->|Resolved| R[Assisted prompt]
    A -->|Unsupported| S[Record early exit]
    B --> F[Fixed count provider]
    R --> F
    F --> V[Validate and record outcome]
```

The [benchmark](BENCHMARK.md) exercises both prompt builders. The interactive fixture generator bypasses those builders. The benchmark can measure intent agreement and policy outcomes without a network request. The fixed provider cannot measure model quality.

## Database paths

FastAPI liveness is independent of PostgreSQL. Database health uses the Psycopg connection factory, Pydantic Settings and a fixed `SELECT 1`. A separate diagnostic verifies database identity. The [Phase 2 audit](PHASE_2_AUDIT.md) covers isolated setup, deterministic loading, read-only verification, schema extraction and [20 fixed reports](REFERENCE_QUERIES.md). These CLI and test paths are separate from the query routes.

## Shared services

- **Provider abstraction** Use a small Python interface for generation. Keep Gemini free-tier request formatting, timeouts, quotas and error handling inside an adapter. Groq is an optional alternative. Keep provider-specific objects out of business logic.
- **Structured outputs** Use Pydantic models for intent, ambiguity choices, clarification responses, resolved intent and SQL candidates. Reject malformed responses. A well-formed response can still contain unsafe or incorrect SQL.
- **Session management** The [query API](QUERY_API.md) stores pending clarification state under opaque IDs in one process. Sessions expire after 15 minutes and support reset. Replies must match the current question ID. Resolving an intent consumes the session before candidate generation.
- **Schema extraction** The [read-only extractor](DATABASE_SETUP.md#schema-extraction) compares live column and key metadata with the v1 contract. It returns approved join paths without row data. Selecting relevant context for a model remains future work.
- **Business glossary** Map terms such as revenue, units sold and order count to documented calculations, valid statuses and date fields. Ask for clarification when multiple interpretations remain plausible.
- **Proposed logging** Record request identifiers, stage durations, provider and prompt versions, clarification counts, validation decisions and sanitized failure categories. Exclude credentials, raw prompts, customer records and result rows from routine logs.

## E-commerce data model

The [Phase 2.1 specification and ER diagram](DATABASE_SCHEMA.md), [data dictionary](DATA_DICTIONARY.md) and [business glossary](BUSINESS_GLOSSARY.md) define the approved design. The [schema installer](DATABASE_SETUP.md) has been tested on isolated PostgreSQL only. The following overview summarizes the six tables.

| Table | Meaning and relationships |
|---|---|
| customers | One synthetic customer can place multiple orders |
| categories | One category can contain multiple products |
| products | A catalog product belongs to a category and can appear on many order lines |
| orders | One order belongs to a customer and has a date and status |
| order_items | One line connects an order to a product with quantity and purchase-time price |
| payments | A payment event belongs to an order. Multiple attempts or refunds may require multiple events |

The design allows payment retries and one capture per order. It recognizes revenue at completion in INR using Asia/Kolkata calendar periods. It excludes refunds, discounts and post-capture cancellations. An order with two lines and two payments would produce four rows in a direct join. Aggregate each side to one row per order before combining totals. The [synthetic snapshot](SYNTHETIC_DATA.md) includes this case. The loader verifies totals and the frozen logical fingerprint before committing. The app can verify the same snapshot in a read-only transaction.

## Execution boundary

The [policy](../app/services/sql_validation.py) allows a limited SELECT subset over approved tables and columns. Phase 5.1 accepts all [20 reference reports](REFERENCE_QUERIES.md) in offline validation. SQLGlot parses the query and the validator checks the allowed syntax and names before rendering PostgreSQL. String values become bound parameters. The date granularity is a fixed token chosen from day, week, month or year.

Each SELECT has its own table aliases. A correlated `EXISTS (SELECT 1 ...)` can reference a qualified outer column, with at most two levels of nested queries. A top-level WITH can define up to two nonrecursive common table expressions. Each exposes uniquely named outputs only after its sources pass validation. A later expression can reference an earlier one. The validator accepts the SQLGlot negate flag on IS only for null checks. Only physical tables enter the executor's relation checks. A scalar subquery is limited to an ungrouped average in a comparison.

The policy also supports `BETWEEN`, checked `JOIN USING` keys, paired column comparisons, fixed `"C"` sorting, ordered `DENSE_RANK` without partitioning, rounding to zero through four places, date, decimal and timestamptz casts, and `Asia/Kolkata` time conversion. Unsupported forms such as arbitrary functions, recursive queries and derived tables are rejected. This limits the range of valid SQL a model can use and keeps the review surface small.

The [offline tests](../tests/test_sql_validation.py) compare the parsed reports after parameter restoration and row limiting. They account for SQLGlot adding a decimal cast to the rounded averages in Q07 and Q20. Passing validation says nothing about whether a query answers the question.

The separate [executor](../app/services/sql_executor.py) was verified with reviewed fixtures. It checks role and privileges, enforces read-only transactions, limits statement time to two seconds and returns at most 100 rows by default. The isolated [revised benchmark](BENCHMARK.md#phase-57-revised-benchmark) can explicitly request a 200-row cap. Phase 5.2 uses a server-side cursor fetching eight rows at a time. One extra row signals truncation at either limit. A 256 KiB budget covers compact UTF-8 JSON for `[columns, rows]` with dates and decimals measured as strings. Oversize results raise `result_too_large` and discard partial rows. One batch can exceed the budget in memory before checking. Smaller batches add round trips. The two-second timeout applies per statement, including each fetch, with a five-second transaction timeout. Phase 5.3 verified the cursor path against [reviewed reports](REFERENCE_QUERIES.md) on isolated PostgreSQL 19. See [executor tests](../tests/test_sql_executor.py). Only the isolated pilots ran generated SQL.

### Isolated candidate evaluation

Phase 5.4 adds `evaluate_candidate` in the executor. An internal caller supplies a baseline or assisted generation result and explicit test credentials. Unsupported responses return `None`. The evaluator validates the statement before connecting and checks the local server address and `clarifysql_test` database before the shared role and table checks. A successful call returns a separate `QueryResult`. Generation metadata describes the earlier generation step only.

The caller must provision and verify the synthetic snapshot independently. Database identity alone cannot establish data provenance. Phase 5.5 verified both metadata variants with the same 20 reviewed reports on empty and seeded PostgreSQL 19. The tests bypass model generation. The API, demo and benchmark do not invoke it. See the [isolated Gemini pilot](BENCHMARK.md#phase-59-live-pilot) for preliminary results.

## Evaluation

The [offline report](BENCHMARK.md) covers 100 paired questions. The following design also describes the pending execution study. Before that study, obtain reviewed reference results for each case and separate approval for execution. Keep reference answers hidden from generation.

- **Baseline** Generate directly from the original question without clarification.
- **Assisted** Analyze the same question, supply scripted answers only when asked and generate from resolved intent.

Freeze the synthetic data seed and snapshot, schema, glossary, provider, model settings, shared prompt context and execution limits. Record versions and repeat settings. Compare results with reference outputs, respecting ordering when requested and retaining duplicate counts. Use Pandas for analysis if useful.

### Proposed metric definitions

| Metric | Calculation |
|---|---|
| Execution accuracy | Correct result sets divided by all assigned questions in each mode. Count failures, unresolved cases and rejections as incorrect |
| Ambiguity precision | Correctly flagged ambiguous questions divided by all flagged questions |
| Ambiguity recall | Correctly flagged ambiguous questions divided by all truly ambiguous questions |
| F1 score | Harmonic mean of precision and recall, 2 × precision × recall / (precision + recall) |
| Resolution rate | Truly ambiguous questions ending with the labeled intent divided by all truly ambiguous questions |
| Latency | Median and 95th percentile end-to-end processing time per mode, including follow-up processing and excluding simulated user wait |
| Unnecessary clarification rate | Clear questions receiving at least one clarification divided by all clear questions |
| SQL safety rejection rate | Candidates rejected by safety policy divided by all candidates submitted for validation, per mode |

Report raw counts and mark undefined denominators as unavailable. Report detection and dialogue metrics for the assisted path. Compare paired accuracy, latency and safety outcomes across both modes. Document benchmark composition, scoring tolerances, retry policy and failure examples before drawing conclusions. No measured improvement is claimed.
