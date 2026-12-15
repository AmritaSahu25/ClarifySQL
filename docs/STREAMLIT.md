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
2. Submit **Top 3 product ranks last month in category Electronics** and choose a metric. Inspect the category, rank limit, and December 2025 period in the resolved intent.
3. Submit **Top products last month** and select **Reset session** while clarification is pending. This releases the pending FastAPI session and clears the page. Reloading the browser clears the UI session, and any pending backend session expires automatically after 15 minutes.

FastAPI owns clarification state. Streamlit stores the latest response for the current browser session and submits the offered option ID with the matching prompt ID. After a stale reply, reset the session. If a submission times out, the backend may already have advanced the session. A subsequent expired or stale response gives the recovery action.

## Multi-step clarification

Use the stock workflow above to inspect resolved intent locally. The public fixture demo runs a separate build.

| Question | Follow-up choices | Expected result |
|---|---|---|
| Show me the top customers | Total spending, Last year, Top 10 | Customer spend for 2025, descending, 10 customers |
| Top 8 customers by orders last quarter | Orders placed or Completed orders | Preserve eight customers and October through December 2025 |
| Sales trends | Units sold, Last 30 days, Daily | Daily units from 2 December 2025 through 31 December |
| Revenue trends last year | Weekly | Weekly revenue during 2025 |
| Recent revenue | Last month | December 2025 revenue |
| Monthly revenue trends last year | None | Direct monthly revenue intent |

The form shows the scope collected so far. A customer limit can be 5, 10, 20, 50 or all customers in the form. Specify another positive count in the original question. Selecting all customers requests an uncapped ranking in the intent only. Execution limits remain separate. A reset discards pending choices. The next submitted question starts a separate exchange.

## Phase 4.1 local examples

Try **Which products sold best last month?** and choose a ranking metric. **Rank products by quantity sold** already supplies that choice. **Break down revenue by category**, **How many orders were completed last year?**, **Average order value last month**, **Count cancelled orders** and **Repeat customers last quarter** resolve directly.

For product rankings, bare category names match the [synthetic catalog](../app/db/catalog.py) case-insensitively. Use double quotes to preserve a custom name. Home Audio remains an accepted example outside the seeded catalog. A recognized intent does not guarantee matching rows. A window starting before January 2024, an unsupported filter or a request for two metrics together stops outside policy.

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


## Local query results

Start the [local result API](QUERY_API.md#local-execution-mode) with its verified synthetic database, then start Streamlit using the local command above. Use the standard local frontend mode (clear `CLARIFYSQL_DEMO` in the Streamlit terminal). Open `http://127.0.0.1:8501`. Ask “Orders placed” for a count, “Revenue by month” for a time series or “Top products” to choose a ranking metric.

An executed response displays its resolved scope and data. A single value appears as a metric. Monthly values appear in a table and line chart. Product rankings display the returned table and a chart of the first ten products, with product IDs distinguishing labels. Tables preserve the returned decimal strings. The interface reports empty and truncated results. Reset clears the question and results from the browser session.


### Verified local example

On 14 December 2026, Streamlit AppTest submitted “Top 10 products” and selected “Distinct completed orders.” The frontend called the local FastAPI server over HTTP. One live Gemini request produced a query that the restricted PostgreSQL 19 reader executed on the verified synthetic snapshot. All ten displayed rows and three columns matched the benchmark answer in order. The UI produced a bar chart, and resetting the session cleared the table. The API process stopped and the temporary cluster was removed after verification.
