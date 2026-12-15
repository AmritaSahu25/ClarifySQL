# ClarifySQL

**What does "top products" mean?** A product can lead by units sold, revenue or distinct orders. ClarifySQL asks which measure to use and preserves the rest of the request. The three measures have different leaders in the [synthetic data](docs/SYNTHETIC_DATA.md).

Version 0.1.0 | [Roadmap](docs/ROADMAP.md) | [Architecture](docs/ARCHITECTURE.md) | [Benchmark](docs/BENCHMARK.md) | [Release checklist](docs/RELEASE.md)

## [Try the live demo](https://clarifysql-sa2g.onrender.com/)

Ask **Top products last month**, then choose **Units sold**. Try **Orders placed** to inspect a fixed SQL example or **Revenue by month** to see a policy rejection.

Use synthetic questions only. The demo uses fixed candidates and independent sample rows. It makes no live AI calls and executes no SQL. The free Render instance may take about a minute to wake after inactivity.

## Quick start

Use Windows PowerShell from the project root with Python 3.14.4. The offline walkthrough needs no PostgreSQL service, private environment file or Gemini key. The frontend requirements include [the backend pins](requirements.txt). Package installation may require network access.

```powershell
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python.exe -B -m pip install -r requirements-frontend.txt
.\.venv\Scripts\python.exe -B -m pip check
```

In the first terminal, start the stock FastAPI server.

```powershell
.\.venv\Scripts\python.exe -B -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

In a second terminal at the same root, start Streamlit.

```powershell
Remove-Item Env:CLARIFYSQL_DEMO -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -B -m streamlit run frontend/streamlit_app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
```

Open [Streamlit](http://127.0.0.1:8501) or try the [PowerShell API example](docs/QUERY_API.md#try-the-default-offline-flow) against [FastAPI](http://127.0.0.1:8000/docs). Use Ctrl+C in each terminal to stop.

1. Ask **Revenue by month**. The stock server returns the resolved intent directly.
2. Ask **Top 3 product ranks last month in category Electronics**. Choose revenue. Check that the category, three ranks with ties and December 2025 remain in the intent. The [reporting clock](docs/BUSINESS_GLOSSARY.md) is fixed at 1 January 2026 in Asia/Kolkata.
3. Ask **Top customers**. Choose **Total spending**, **Last year** and **Top 10**. Compare with **Top 10 customers by total spending last year**, which resolves directly.
4. Ask **Sales trends** to choose a measure, period and grouping. See [multi-step examples](docs/STREAMLIT.md#multi-step-clarification).
5. Follow [fixture review](docs/STREAMLIT.md#fixture-review) to inspect an unexecuted candidate and a policy rejection. The populated and empty tables are independent synthetic examples. They never answer the submitted question.

## Optional AI interpretation

The [Gemini intent fallback](docs/LLM_INTEGRATION.md#phase-43-intent-extraction) handles unfamiliar wording when explicitly enabled on the local server. The app checks the proposed report, asks for missing choices and shows the interpretation for confirmation. Only the offline integration has been tested. The stock server and public demo keep this feature disabled.

## What the comparison shows

The [offline benchmark](docs/BENCHMARK.md) pairs the same 100 questions across two paths. The baseline sends the original question directly to generation. The assisted path analyzes intent first and uses scripted replies when prompted. Both use the same fixed order-count SQL regardless of the question.

| Observation | Result |
|---|---:|
| Baseline candidates reaching validation | 100/100 |
| Assisted requests matching the full labeled intent | 100/100 |
| Ambiguous requests resolved correctly | 50/50 |
| Clear requests receiving unnecessary prompts | 0/50 |
| SQL execution accuracy in either mode | Unmeasured |

Phase 4.1 added support for the four patterns behind all 20 earlier misses. These are development examples, so the scores describe regression coverage only. A policy check can accept a count of orders even when the user asked for revenue. **The offline benchmark does not execute generated SQL.** These results cannot establish an improvement in SQL correctness.

## Full Phase 8 evaluation

Across 100 synthetic development questions, Gemini matched 48 expected results directly and 79 with clarification. Forty assignments improved and nine regressed. See the [live results and limitations](docs/BENCHMARK.md#phase-8-live-results).

## SQL validation

The [validator](docs/ARCHITECTURE.md#execution-boundary) accepts all 20 unchanged [reference reports](docs/REFERENCE_QUERIES.md), up from 3. The offline tests check SQL structure, parameter order and physical table names. In a separate [five-question Gemini pilot](docs/BENCHMARK.md#phase-59-live-pilot), baseline matched 2/5 and assisted matched 1/5. Four rankings missed the required column count and one provider request failed. The [version 2 rerun](docs/BENCHMARK.md#phase-511-paired-rerun) matched 2/5 in both modes. Only the order count and revenue matched. In the [2.1 pilot](docs/BENCHMARK.md#phase-513-paired-pilot), baseline matched 4/5 and assisted matched 5/5 on the same five development questions. The difference came from the top-ten product ranking. These results do not estimate full benchmark accuracy. The hosted launcher supports live results on the synthetic database.

For local FastAPI results from the synthetic database, see [local execution mode](docs/QUERY_API.md#local-execution-mode) and [displaying results in Streamlit](docs/STREAMLIT.md#local-query-results).

## Reproduce offline

Use a fresh PowerShell session with the dependencies above. The flags disable opt-in database stages. The test filters exclude four live connection tests and the successful database health check.

```powershell
$env:CLARIFYSQL_RUN_DB_TESTS = '0'
$env:CLARIFYSQL_RUN_METADATA_TESTS = '0'
$env:CLARIFYSQL_RUN_SEED_TESTS = '0'
Remove-Item Env:CLARIFYSQL_REFERENCE_CASE, Env:CLARIFYSQL_DEMO -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q --tb=short --ignore=tests/test_connection.py -k 'not test_database_health_endpoint'
.\.venv\Scripts\python.exe -B -m scripts.benchmark
.\.venv\Scripts\python.exe -B -m scripts.generate_data
```

The hosted release offline run passed 462 tests, skipped 160 and deselected one. Compare benchmark counts, since local timings vary. The generator prints counts and a fingerprint for 22,715 synthetic rows. See the [isolated audit](docs/PHASE_2_AUDIT.md#test-sequence) for separate database checks.

## Explore the implementation

| Area | Entry points |
|---|---|
| HTTP and UI | [FastAPI](app/main.py), [query routes](app/query_routes.py), [Streamlit](frontend/streamlit_app.py), [session lifecycle](docs/QUERY_API.md) |
| Clarification | [Intent analyzer](app/services/intent_analyzer.py), [dialogue](app/services/clarification.py), [Pydantic contracts](app/schemas) |
| Generation | [Prompts](docs/PROMPT_DESIGN.md), [Gemini adapter](docs/LLM_INTEGRATION.md), [historical smoke test](docs/PHASE_3_AUDIT.md). Live calls need separate approval. |
| SQL controls | [SQLGlot policy](app/services/sql_validation.py), [reviewed-fixture executor](app/services/sql_executor.py). The query routes never call the executor. |
| PostgreSQL 19 | [Optional health setup](docs/LOCAL_DATABASE.md), [schema and ER diagram](docs/DATABASE_SCHEMA.md), [dictionary](docs/DATA_DICTIONARY.md), [setup and extraction](docs/DATABASE_SETUP.md), [20 reference reports](docs/REFERENCE_QUERIES.md) |
| Verification | [Tests](tests), [roadmap](docs/ROADMAP.md), [release checklist](docs/RELEASE.md) |

For a local rehearsal run `.\.venv\Scripts\python.exe -B -m scripts.serve_demo` with ports 8001 and 8501 free. See the [Render setup](docs/RELEASE.md#3-synthetic-demo-on-render). Keep the fixture API on loopback. There is no user authentication. Pending sessions live in one process and expire after 15 minutes. A restart clears them. Private settings belong outside Git.
