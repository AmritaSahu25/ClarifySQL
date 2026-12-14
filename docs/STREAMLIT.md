# Streamlit frontend

Run these commands in Windows PowerShell from the ClarifySQL checkout. The frontend uses the existing virtual environment and a separate set of pinned dependencies.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-frontend.txt
```

## Stock offline workflow

Start FastAPI in one terminal.

```powershell
.\.venv\Scripts\python.exe -B -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Start Streamlit in another terminal.

```powershell
Remove-Item Env:CLARIFYSQL_DEMO -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -B -m streamlit run frontend/streamlit_app.py --server.address 127.0.0.1 --server.headless true --browser.gatherUsageStats false
```

Open http://127.0.0.1:8501.

1. Submit **Revenue by month** to see a direct resolved intent.
2. Submit **Top 3 product ranks last month in category "Home Audio"** and choose a metric. Inspect the category, rank limit, and December 2025 period in the resolved intent.
3. Submit **Top products last month** and select **Reset session** while clarification is pending. This releases the pending FastAPI session and clears the page. Reloading the browser clears the UI session, and any pending backend session expires automatically after 15 minutes.

FastAPI owns clarification state. Streamlit stores the latest response for the current browser session and submits the offered metric ID with the matching prompt ID. After a stale reply, reset the session. If a submission times out, the backend may already have advanced the session. A subsequent expired or stale response gives the recovery action.

## Fixture review

Start the separate demo API in a terminal. It uses the query routes with a fixed generator and serves an independent sample table.

```powershell
.\.venv\Scripts\python.exe -B -m uvicorn frontend.demo_api:app --host 127.0.0.1 --port 8001
```

Restart Streamlit with the demo flag in its terminal.

```powershell
$env:CLARIFYSQL_DEMO = '1'
.\.venv\Scripts\python.exe -B -m streamlit run frontend/streamlit_app.py --server.address 127.0.0.1 --server.headless true --browser.gatherUsageStats false
```

- Submit **Orders placed** to inspect an unexecuted SQL fixture.
- Submit **Revenue by month** to see the policy reject a fixed multi-statement fixture.
- Switch **Sample rows** between **Populated** and **Empty**. These examples display fixed synthetic data from FastAPI independently of the question.

The stock API returns typed intent and candidate outcomes. The demo API supplies both table states without introducing an execution or result-row contract into the stock API. Live Gemini use requires separate approval.

## Verification

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q tests/test_streamlit_frontend.py tests/test_query_api.py
.\.venv\Scripts\python.exe -B -m pip check
```
