# Baseline prompt v1.0

Build a Phase 3.2 GenerationRequest by calling build_baseline_request(question) from app.services.prompt_builder. The caller receives the system instruction and question as separate fields. Building a request requires neither provider settings nor a Gemini client. Review the [baseline template](../app/prompts/baseline_v1.txt), [shared business rules](../app/prompts/business_rules_v1.txt) and [context renderer](../app/services/schema_context.py) when changing system instructions.

## Context sources

Snapshot mode reads the version-controlled schema_v1.json. Explicit source="live" delegates to the existing read-only extractor on an initialized target. Both modes check the canonical metadata digest recorded in the Phase 2 audit before rendering any catalog text. Missing access and schema drift raise SchemaExtractionError. The v1 renderer preserves column order and displays types, nullability, primary keys, unconditional unique keys and foreign-key direction. Including every approved table makes the baseline reproducible and gives it the joins needed for cross-table questions.

## Business context and evaluation

The shared business rules contain curated metric definitions and the local evaluation cutoff. The baseline chooses an interpretation for an ambiguous question and records it in assumptions. Unsupported questions receive null SQL. The question occupies the user field even when it contains template markers or instructions. Input separation preserves message roles. SQL validation and execution controls belong to a later phase.

The builder reads the mode-specific template, shared business rules and schema snapshot in snapshot mode. The full glossary contains worked answers, so update the curated rules alongside any glossary change. Keep benchmark files, query texts, winners, result values and example records outside those assets. The caller supplies the question and is responsible for its contents.

## Verification and versioning

Run tests/test_prompt_builder.py with the existing virtual environment. Tests check source isolation, metadata, business rules, failed live extraction and question validation. A SHA-256 assertion freezes the reviewed 5,477-character system instruction. An intentional change to the input contract, business definitions or schema requires reviewing the resulting prompt and updating the version and regression fixture together. Live-mode tests use the previously verified extractor through a test double.

An offline inspection from the repository root:

```powershell
.\.venv\Scripts\python.exe -B -c "from app.services.prompt_builder import build_baseline_request; print(build_baseline_request('Count customers').system_instruction)"
```

## Assisted prompt assisted-1.0

Call SQLGenerator.generate_assisted(state) after starting or advancing the offline dialogue. For clear or resolved intent the [assisted template](../app/prompts/assisted_v1.txt) uses the same glossary rules and approved schema snapshot as the baseline. The user message contains only the typed intent serialized as JSON. A value supplied by the user, such as a category name, stays in that message. Other dialogue states pass through unchanged. The version in the result envelope identifies the assisted prompt, and the output remains a candidate for inspection.
