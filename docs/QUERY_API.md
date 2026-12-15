# Query API

The FastAPI application resolves analytical questions and, when an application-supplied provider is available, returns SQL candidates for inspection. The stock server operates offline and returns resolved intent. The query routes never execute SQL.

| Route | JSON body | Outcome |
| --- | --- | --- |
| `POST /queries` | `question` | A clarification prompt, resolved intent, an unsupported request, or a candidate outcome. |
| `POST /queries/clarifications` | `session_id`, `question_id`, `answer` | Submit an offered option ID or label. The outcome can be another prompt, resolved intent, a candidate outcome, or `unresolved` after the third invalid answer for one field. |
| `POST /queries/reset` | `session_id` | End a pending session. A successful reset returns HTTP 204. |

The `status` field identifies the response type. A `pending` response includes `session_id` and `clarification.question.id`. Use the latest prompt ID after every answer, including valid intermediate replies. A terminal response carries an intent where applicable. When a provider is supplied, `candidate` carries the existing result envelope, `provider_unsupported` carries the provider's unsupported result, and `rejected` carries a policy reason without candidate text. A candidate passed the syntax policy and remains `not_executed`.

An absent, expired, reset, or completed session returns HTTP 404. A stale prompt ID within an active session returns HTTP 409 and preserves the current turn. Malformed requests return a generic HTTP 422. Provider failures return HTTP 502. Capacity or unavailable generation or validation services return HTTP 503.

## Try the default offline flow

With the local FastAPI server running, start a product ranking and reply with one offered option.

```powershell
$pending = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/queries' `
  -ContentType 'application/json' -Body (@{ question = 'Top products last month' } | ConvertTo-Json)

Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/queries/clarifications' `
  -ContentType 'application/json' -Body (@{
    session_id = $pending.session_id
    question_id = $pending.clarification.question.id
    answer = 'units_sold'
  } | ConvertTo-Json)
```

The response is `intent_ready` and includes the resolved December 2025 reporting period. The interactive API schema is also available at `/docs`.

## Multi-step replies

Read `clarification.assessment.ambiguity.field` for the active field and `clarification.question.options` for the allowed IDs and labels. For **Top customers**, submit `customer_spend`, then `last_year`, then `10` as strings in successive requests. After each pending response use its new `question.id` with the same `session_id`. Only the final response can return a candidate or resolved intent. The server owns the remaining fields and the accumulated intent.

`turn` is the attempt number for the current field. A valid answer starts the next field at one. An invalid option repeats the same field with a new ID. A stale prompt returns HTTP 409 without spending an attempt. Neither retries nor progress extend the original session expiry.

## Session and provider lifecycle

The server holds up to 256 pending sessions in a single process. Each session expires 15 minutes after creation regardless of retries. Reset or a terminal answer consumes the session. If the provider fails after the final reply, start a new question. Restarting the server clears pending state, and multiple worker processes do not share sessions. A session ID grants access to that pending exchange, so keep it private. Requests send IDs in JSON bodies and successful responses request no caching.

An embedding application can supply an offline generator factory through `app.state.candidate_factory`. The factory is called only when intent is ready. Tests use an injected fake provider. Live Gemini use requires separate approval.


## Optional interpretation review

Only a server-supplied `app.state.intent_factory` enables fallback interpretation. A request body cannot turn it on. When an interpretation comes from the provider, the final pending field is `confirmation`. Review `clarification.assessment.intent` against the original question, then submit `confirm` or `decline` with the latest IDs. Declining consumes the session and returns `unresolved` with reason `declined`. Confirming returns `intent_ready` on the intent-only server. A separately configured candidate provider can run only after confirmation. Provider failures return HTTP 502 and configuration failures return HTTP 503. See [intent extraction](LLM_INTEGRATION.md#phase-43-intent-extraction).


## Local execution mode

The local result server requires the verified synthetic PostgreSQL snapshot, Gemini settings and the test reader credentials described in [reference query setup](REFERENCE_QUERIES.md#repeat-the-checks). Set `CLARIFYSQL_TEST_PORT` and `CLARIFYSQL_TEST_APP_PASSWORD` in the server process. For an authorized live run use the following command from the repository root.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.serve_results --allow-live-gemini --allow-execution
```

Open `http://127.0.0.1:8000/docs`. Submit a question to `POST /queries`. For a pending question, send the session ID, question ID and answer to `POST /queries/clarifications`. Both routes return `executed` after successful generation and restricted execution. The response includes `intent`, ordered `columns`, positional `rows` and `truncated`. Dates use ISO strings and decimals use strings to preserve precision. An empty report has an empty rows array. The normal limit is 100 rows with a 256 KiB result budget.

An unavailable database or unsafe connection returns HTTP 503, a timeout returns 504 and an oversized result returns 422. Validation rejections use the existing `rejected` response. The dedicated server binds to loopback, verifies the synthetic snapshot at startup and disables provider retries. Run it for trusted local use with the isolated reader. The hosted fixture app uses its existing startup command.
