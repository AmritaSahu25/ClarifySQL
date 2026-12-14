# Query API

The FastAPI application resolves analytical questions and, when an application-supplied provider is available, returns SQL candidates for inspection. The stock server operates offline and returns resolved intent. The query routes never execute SQL.

| Route | JSON body | Outcome |
| --- | --- | --- |
| `POST /queries` | `question` | A clarification prompt, resolved intent, an unsupported request, or a candidate outcome. |
| `POST /queries/clarifications` | `session_id`, `question_id`, `answer` | Submit an offered option ID or label. The outcome can be another prompt, resolved intent, a candidate outcome, or `unresolved` after the third invalid answer. |
| `POST /queries/reset` | `session_id` | End a pending session. A successful reset returns HTTP 204. |

The `status` field identifies the response type. A `pending` response includes `session_id` and `clarification.question.id`. Keep the latest prompt ID after each retry. A terminal response carries an intent where applicable. When a provider is supplied, `candidate` carries the existing result envelope, `provider_unsupported` carries the provider's unsupported result, and `rejected` carries a policy reason without candidate text. A candidate passed the syntax policy and remains `not_executed`.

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

## Session and provider lifecycle

The server holds up to 256 pending sessions in a single process. Each session expires 15 minutes after creation regardless of retries. Reset or a terminal answer consumes the session. If the provider fails after the final reply, start a new question. Restarting the server clears pending state, and multiple worker processes do not share sessions. A session ID grants access to that pending exchange, so keep it private. Requests send IDs in JSON bodies and successful responses request no caching.

An embedding application can supply an offline generator factory through `app.state.candidate_factory`. The factory is called only when intent is ready. Tests use an injected fake provider. Live Gemini use requires separate approval.
