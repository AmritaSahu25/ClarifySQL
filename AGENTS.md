# Working on ClarifySQL

ClarifySQL is an e-commerce analytics application. Its central question is whether asking targeted questions improves Text-to-SQL accuracy. Preserve the existing foundation.

## Start each task

1. Confirm the repository root, branch and working tree with `Get-Location`, `git rev-parse --show-toplevel` and `git status -sb`. Preserve user changes.
2. Read the local project status file if present, the [roadmap](docs/ROADMAP.md), the [architecture](docs/ARCHITECTURE.md) and the relevant [README](README.md) sections. Inspect the actual code and tests before editing. Verify dated claims against the current checkout.
3. Work on one approved phase at a time. A roadmap entry is not permission to start. Present a short plan before significant changes. Keep unrelated files untouched.

## Engineering rules

- Use Windows PowerShell from the repository root and the existing `.venv\Scripts\python.exe`. Do not recreate the environment as a routine setup step.
- Preserve the project structure and conventions. Reuse the settings loader, connection factory and FastAPI app. Keep routing, business logic, provider calls and database access separate.
- Write small, maintainable, testable modules with type hints and useful documentation. Handle failures explicitly and return safe errors.
- Avoid unnecessary dependencies. Use the agreed stack in the architecture. Obtain explicit approval before adding Docker, LangChain, LangGraph, Redis, vector databases, paid services or additional frameworks.

## Data and security

- Never expose or commit credentials. Never display private environment files. Use the existing settings loader and keep secrets out of prompts, logs, fixtures and reports.
- Use synthetic records only. Never use private customer information.
- Obtain explicit approval before any destructive database operation. Keep schema ownership and data loading separate from runtime access.
- Never use a PostgreSQL superuser for AI-generated SQL. Treat all model output as untrusted. Do not execute generated SQL, including in tests or benchmarks, until validation, restricted SELECT privileges, read-only transactions and execution limits are implemented and verified. If any safeguard is unavailable, stop execution.
- Never perform destructive Git operations. Do not commit or push without explicit user approval for the action.

## Verification and handover

Review tests for side effects and run relevant automated tests after changes. From the repository root use the following PowerShell commands as applicable.

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider
.\.venv\Scripts\python.exe -B -m scripts.check_db
git status -sb
git diff --check
```

The live tests require local PostgreSQL. If sandbox restrictions block access, request narrowly scoped approval. Do not change credentials or grants to resolve a sandbox issue. Inspect new files separately because ordinary Git diffs omit untracked files.

Report actual commands, results, failures and skipped checks. Never invent results or equate passing tests with coverage. Update the ignored local project status file (docs/PROJECT_STATUS.md) after every completed milestone with evidence, limitations and the next approval boundary. Explain important decisions in beginner-friendly language. Include interview concepts and one concrete trade-off in each phase handover. Ask for approval before proceeding to the next phase.
