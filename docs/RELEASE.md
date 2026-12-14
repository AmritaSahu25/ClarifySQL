# Local release review

The review target is the offline ClarifySQL demo. Use the [README](../README.md) for setup and the [benchmark report](BENCHMARK.md) for expected results.

## 1. Review the local files

Run in PowerShell at the repository root. These commands leave the index unchanged.

```powershell
git status -sb
git diff --stat
git diff --check
git diff --cached --check
git ls-files --others --exclude-standard
git check-ignore -v .env .env.gemini .venv/Scripts/python.exe
git ls-files -- .env '.env.*' '*.pem' '*.key' '*.dump' '*.backup'
git remote
```

- Expect ignore matches for both private environment paths and the virtual environment. Only the public template `.env.example` should match the tracked-file query. Ignore rules cannot protect a file already tracked.
- Review new files individually. Include the schema JSON, prompt text, reference SQL, frontend, both dependency files and tests when preparing the proposed file list. Ordinary diffs omit untracked files.
- Before sharing, inspect the proposed contents and history for credentials, machine-specific details, private logs, dumps and screenshots. Review local paths in the historical audits. Record findings without printing secrets. Stop for remediation if sensitive material is found.
- Agree on repository owner, name, visibility and licensing before GitHub creation. Review the exact file list and staged changes before any approved commit. Require separate approval for committing, pushing and publishing.

## 2. Reproduce the candidate

After an approved commit, check out that exact revision into an empty directory. Record its Git hash, Windows and Python versions. Start without private settings, inherited database test flags or an existing environment. Follow the [quick start](../README.md#quick-start), then [run the offline checks](../README.md#reproduce-offline). Record dependency failures and skips. Missing Streamlit can skip the frontend tests.

| Check | Expected observation |
|---|---|
| [Stock API and UI](STREAMLIT.md#stock-offline-workflow) | Direct revenue intent, then a ranking prompt that preserves category, dates and limit. Reset clears a pending session. |
| [Fixture demo](STREAMLIT.md#fixture-review) | Orders placed shows an unexecuted count. Revenue by month shows rejection and clears the SQL. Switching sample tables shows two rows or none. |
| [Paired runner](BENCHMARK.md) | Baseline accepts 100 fixtures. Assisted accepts 80 and stops 20 early. Resolution is 40/50. Both execution accuracy fields are null. |
| [Data generator](SYNTHETIC_DATA.md) | Verify all six counts and the logical fingerprint without loading a database. |

Keep a record of the revision, commands, outcomes and limitations. A source copy tested with an existing interpreter cannot establish that a fresh dependency installation works.

## 3. Decide how to host

The current [client](../frontend/api.py) calls loopback from the Streamlit process. The stock API uses port 8000 and the fixture API uses 8001. Separate hosts or isolated containers would break this connection. Use the local demo until a hosting target and access controls are approved.

For an approved private rehearsal, keep Streamlit and one API worker in the same network namespace. Use the [fixture commands](STREAMLIT.md#fixture-review) with one worker and no database or provider credentials. Keep the API private. The stock server has a liveness route. For the fixture server use `GET /demo/tables/empty` and expect an empty `product_units` array. Check the UI separately on port 8501.

Before exposing any service, review authentication, TLS, request limits, session privacy, log redaction, monitoring and rollback with the chosen host. Multiple API workers need a shared session design or reliable routing to the owning worker. Restarting loses all pending exchanges.

Deployment requires explicit approval. Repeat the smoke checks above on the approved target. If checks fail, withdraw access, stop the new processes and restore the previous approved build if available. Start a new question after restart. Do not enable live generation or SQL execution as a fallback.
