# Gemini configuration and provider contracts

Baseline SQL generation and optional intent extraction

The existing [settings module](../app/core/config.py) now defines two independent loaders. The health API, database scripts and offline tests continue to work without Gemini credentials. The provider interface and adapter are described below.

## Configuration boundary

Use get_settings() for application and database configuration. The provider factories load get_llm_settings() only when requested. The latter reads process variables and the optional project-root .env.gemini file. Process variables take precedence. Neither loader reads the other loader's file. Keep the Gemini block commented in .env because the database settings reject unexpected fields.

No key is required for this milestone. When a live integration is separately approved, supply secrets privately through process variables or a local .env.gemini file. The [public template](../.env.example) includes a commented block. Copy only that block's six assignments into the private file and remove their comment markers. Never paste real keys into chat, source, test fixtures or logs. Git ignores .env.gemini. The file is plaintext, so restrict local access. An ignored file is not encrypted.

| Variable | Default | Validation |
|---|---|---|
| LLM_PROVIDER | gemini | Only gemini |
| GEMINI_API_KEY | Unset | Required by the Gemini loader. Rejects blank, whitespace-containing and common placeholder values. |
| GEMINI_MODEL | gemini-3.1-flash-lite | Lowercase Gemini identifier of at most 100 characters, with alphanumeric segments separated by dots or hyphens |
| LLM_TIMEOUT_SECONDS | 30 | 1–120 seconds |
| LLM_MAX_RETRIES | 2 | 0–3 retries |
| LLM_MAX_OUTPUT_TOKENS | 2048 | 1–8192 tokens |

The bounds are application choices. The Gemini adapter applies these settings and controls retries. A syntactically valid model or key has no guarantee of service access. Check the [Google model page](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite) and [pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite) before any approved live check. No automatic fallback or billing change is configured.

The immutable settings object wraps the key in SecretStr and excludes it from repr and Pydantic dumps. Use the loader's LLMConfigurationError at the application boundary. Do not log exception inputs, settings internals or the unwrapped key. The loader intentionally reports a generic failure to avoid disclosing private values.

## Offline verification

The [official Google GenAI SDK](https://ai.google.dev/gemini-api/docs/libraries) is pinned at google-genai 3.9.0. The resolver accepted Python 3.14.4, HTTPX2 2.18.1 and Pydantic 2.14.4 with the existing 31 pins unchanged. The SDK and 13 new dependencies bring the requirements to 45. Installed versions matched all pins.

```powershell
.\.venv\Scripts\python.exe -B -m pip check
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q tests/test_config.py tests/test_llm_config.py
```

The [tests](../tests/test_llm_config.py) use temporary files and dummy keys. They import the SDK and construct local options without instantiating a client. They do not authenticate, list models or send prompts.

## Phase 3.2 provider interface

The synchronous [LLMProvider protocol](../app/llm/base.py) exposes generate(request) returning a GenerationResponse. A provider can conform by implementing the signature without inheritance. The protocol supports static typing and lightweight test doubles. It cannot enforce provider behavior at runtime. The [offline fake](../tests/test_llm_models.py) exercises the boundary without an SDK client.

The [request and response contracts](../app/llm/models.py) reject unknown fields and coercion. They trim text and reject blank required strings. The request keeps system_instruction (up to 32,768 characters) separate from question (2,000). This preserves input roles for future formatting. It does not prevent prompt injection.

| Required response field | Rule |
|---|---|
| status | candidate or unsupported |
| sql | Nonblank text up to 16,384 characters for a candidate. Explicit null for unsupported. |
| interpretation | Nonblank text up to 1,000 characters |
| assumptions | JSON array of up to ten nonblank strings, each at most 500 characters. Use an empty array when none apply. |

Use GenerationResponse.model_json_schema() for the provider-facing shape. Use parse_response(raw) on returned JSON. It accepts at most 65,536 characters, rejects duplicate fields and checks the status and SQL combination locally. The generated JSON schema alone does not express that cross-field rule. Assumptions become an immutable tuple in Python and serialize as an array.

An unsupported question is a valid answer. Malformed output raises [ProviderError](../app/llm/exceptions.py) with INVALID_RESPONSE. Other categories reserve names for adapter failures. Do not attach raw model text or SDK exceptions to caller-facing errors. Model repr omits free text, but intentional serialization includes it. Do not log serialized payloads.

The [application result](../app/schemas/sql_generation.py) pairs the validated response with separately constructed provider, model, schema_version and prompt_version metadata. Execution status can only be not_executed. Never construct metadata from model output. A structurally valid candidate can contain unsafe or incorrect SQL. No statement parsing, execution or database access is supplied by these contracts.

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q tests/test_llm_models.py tests/test_sql_generation_models.py
```

## Phase 3.3 Gemini adapter

The [factory](../app/llm/factory.py) accepts validated LLMSettings or loads them when called. The [adapter](../app/llm/gemini.py) opens a scoped synchronous SDK client per attempt, targeting the Gemini Developer API. It sends the instruction separately from the question and requests one JSON response using the Phase 3.2 schema. It accepts a completed text candidate, ignores thought parts and validates the returned JSON locally. Unsupported analytical questions can produce a valid unsupported result.

Timeouts apply per attempt, in milliseconds at the SDK boundary. The adapter owns retries for timeouts, network failures and selected server errors. The SDK gets one attempt per call. Backoff starts at half a second and doubles. At the default settings up to three requests are possible. A timeout after submission may have consumed quota.

HTTP 429 with a structured RetryInfo hint maps to rate_limit. Other 429 responses conservatively map to quota. Both end the call immediately. Authentication failures, missing models, blocked content and incomplete or malformed results also end the call. Unexpected exceptions produce the unknown category. Failure messages expose only the category.

Run tests/test_gemini_provider.py to verify factory loading, SDK request formatting, cleanup, retries, refusal handling and sanitized exceptions. An in-memory HTTP transport exercises the installed SDK serialization path. Live account authentication, model availability and service acceptance of the response schema require a separately approved live check.

## Review checkpoint

The [generation service](../app/services/sql_generator.py) accepts a provider and its configured identity. Its generate method takes a question and optional schema source, then returns the validated response and application-owned metadata. The CLI defaults to snapshot context. Explicit live schema mode uses the read-only catalog extractor.

Inspect usage offline with `python -m scripts.generate_sql --help`. A real generation invocation requires --question and --allow-live-gemini. Success returns JSON and exit code 0 for both candidate and unsupported answers. Provider and configuration failures return exit code 1. The mocked CLI tests exercise the service with synthetic questions. See the [final audit](PHASE_3_AUDIT.md) for the five live smoke results and SQL review.


## Phase 4.3 intent extraction

The [local intent server](../scripts/serve_intent.py) is separate from the stock and Render launchers. The stock app and hosted fixture API never enable the fallback automatically, even when a key is present. The local runner requires `--allow-live-gemini` and separate authorization before sending synthetic questions. It binds to 127.0.0.1 port 8000. It leaves SQL generation disabled. Review the interface and test the integration without credentials or external requests.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.serve_intent --help
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q tests/test_intent_fallback.py tests/test_query_api.py tests/test_streamlit_frontend.py
```

1. The local analyzer handles known wording and opens its own prompts. It stops on unavailable data. Only an outside-policy question can trigger the optional provider. Additional checks block blank input and common unsupported cost and profit requests.
2. The [adapter](../app/llm/gemini.py) sends the original question separately from the [intent instructions](../app/prompts/intent_v1.txt) and the response schema. There are no database rows, session IDs, prior messages or table metadata in the intent prompt. A model request can incur retries under the configured settings. Use synthetic text only.
3. The [fallback](../app/services/intent_fallback.py) accepts an approved report phrase, period, grouping, numeric limit and catalog category. Unexpected fields, including SQL, fail validation. The server checks explicit numbers, supported relative periods, known categories and grouping words before asking the existing rules to interpret a normalized request. These checks cannot detect every omitted condition or misinterpreted business term.
4. A proposed report enters the same session flow as other questions. Missing information comes first. A final confirmation lets the user review the full interpretation or discard it. Subsequent replies do not invoke the extractor again.

The [offline SDK test](../tests/test_intent_fallback.py) simulates "Who are my most valuable customers?" as a customer ranking. It verifies the metric, period, limit and confirmation sequence against a scripted reply. The real model's interpretation and acceptance of this schema still require a separately approved live evaluation.
