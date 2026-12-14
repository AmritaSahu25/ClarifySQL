# ClarifySQL architecture

**Target** A portfolio-ready e-commerce analytics application with an interactive frontend, secure query execution, automated tests, documented comparative evaluation and reproducible setup.

## Current request flow

```mermaid
flowchart TD
    UI[Streamlit] --> API[FastAPI query routes]
    API --> A[Analyze intent]
    A -->|Ambiguous| P[Pending session]
    P -->|Prompt and matching reply| API
    A -->|Unsupported| U[Explain limitation]
    A -->|Clear or resolved| C{Provider supplied?}
    C -->|Stock server| I[Return intent]
    C -->|Fixture demo| G[Fixed candidate]
    G --> V[SQLGlot policy]
    V --> D[Display candidate or rejection]
    UI -->|Demo only| T[Independent synthetic table endpoint]
```

The [analyzer](../app/services/intent_analyzer.py) applies a bounded grammar and the [glossary](BUSINESS_GLOSSARY.md). A ranking can lack a metric while already specifying a time window, category and limit. The [dialogue](../app/services/clarification.py) merges an offered metric into that scope. Three invalid answers end the exchange. Stale prompt IDs do not consume a turn.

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

The [policy](../app/services/sql_validation.py) allows a limited SELECT subset over approved tables and columns. It rejects unsupported syntax, including subqueries and window functions. String literals become bound parameters. Passing validation says nothing about whether a query answers the question.

The separate [executor](../app/services/sql_executor.py) was verified with reviewed fixtures. It checks role and privileges, enforces read-only transactions, limits statement time to two seconds and returns at most 100 rows. Result bytes are uncapped. See [executor tests](../tests/test_sql_executor.py). Generated SQL remains unexecuted.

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
