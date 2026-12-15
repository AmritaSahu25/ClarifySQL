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
| [Paired runner](BENCHMARK.md) | Both paths accept 100 fixtures each. Assisted resolution is 50/50 on the development cases. Both execution accuracy fields are null. |
| [Data generator](SYNTHETIC_DATA.md) | Verify all six counts and the logical fingerprint without loading a database. |

Keep a record of the revision, commands, outcomes and limitations. A source copy tested with an existing interpreter cannot establish that a fresh dependency installation works.

## 3. Synthetic demo on Render

[render.yaml](../render.yaml) describes one free Python web service. Use Python 3.14.4, build with `python -m pip install -r requirements-frontend.txt` and start with `python -B -m scripts.serve_demo`. For manual setup set `PYTHON_VERSION` to `3.14.4`, turn automatic deployment off and set the health check to `/_stcore/health`. Supply no Gemini or database credentials.

The [launcher](../scripts/serve_demo.py) starts a single fixture API on 127.0.0.1:8001, waits for the empty table endpoint and starts Streamlit on Render's assigned port. Only Streamlit faces visitors. The API and UI must share loopback. Run the same module locally with the virtual environment for a loopback rehearsal on port 8501. Stop with Ctrl+C.

Use only synthetic questions. This public demo has no authentication and no persistent user storage. Pending sessions expire after 15 minutes or disappear on restart. Free hosting can sleep during inactivity. Repeat the [fixture walkthrough](STREAMLIT.md#fixture-review) after deployment and verify that rejection clears previous SQL. If checks fail, suspend the service or restore a previously verified revision. Never enable live generation or SQL execution as a fallback.


## Moving the public demo to live results

The deployed fixture configuration launches `scripts.serve_demo`. The local results launcher starts FastAPI on loopback and verifies a local `clarifysql_test` snapshot. To serve live results at the existing public address:

1. Provision PostgreSQL in the web service's region and load the frozen synthetic snapshot. Verify its fingerprint. Reserve the owner and loader credentials for setup. Give the web service only the dedicated reader login. [Render database setup](https://render.com/docs/postgresql-creating-connecting)
2. Add a hosted connection configuration for the approved internal hostname and database identity. Keep the local evaluator's loopback checks and the shared validation, read-only transaction, privilege, row, byte and timeout checks. Test the hosted reader against the actual grants.
3. Set the Gemini key and reader credentials in the Render service environment. Choose a visitor rate limit and an overall request budget before exposing generation. [Render secrets](https://render.com/docs/configure-environment-variables)
4. Update the launcher and Blueprint so Streamlit listens on the public port and calls the results API on the service's private loopback port. Publish the reviewed application changes and deploy the selected revision. Verify a clarified ranking and its chart from the public URL. Keep the fixture launcher available for rollback.

Free Render Postgres expires 30 days after creation. A persistent portfolio deployment needs a database plan or replacement strategy that covers its expected lifetime. [Render free plan](https://render.com/docs/free)


### Live hosted settings

The existing launcher selects the hosted result API when `CLARIFYSQL_LIVE_RESULTS=1`. Configure the database host, restricted reader password and Gemini API key as service environment variables or in the Render secret file `clarifysql-runtime.env`. The single API worker admits three question or clarification submissions per browser session per ten minutes, five per minute across sessions and fifty per rolling day. Restarting the worker clears these in-memory counters. The Gemini account's own billing and quota settings apply independently.
