# HBntory Web Client

The public homepage lets visitors ask about products, compare branch stock and
plan collections without signing in. The assistant can suggest where to collect
an order. It cannot reserve products, change stock or provide shipment dates.

**Local verification on 16 December 2026** — The desktop and mobile browser
checks and both proxy tests passed. Seven live questions also passed at
1,440 px and 390 px in a headless browser. These checks cover the local
Docker setup with native Ollama.

## Start and open

For a new checkout, follow the [AI service setup](../ai_service/README.md#start-the-service)
to configure `.env`, download the model and load sample stock. For daily use,
start Ollama on the host and run these commands from the repository root.

```bash
docker compose up -d --build --wait
docker compose ps
```

Open **[http://localhost:8080](http://localhost:8080)**. Nginx serves the site
on the local machine and forwards questions to the AI Query Service. Compose
starts both services. If the port is busy, change `WEB_PORT` in the root `.env`,
run `docker compose up -d` and open the new port. Avoid `5500` and `5501` for
Compose because the client uses those ports for Live Server development.

### Guest and signed-in views

Guests see **Login** and **No sign-in required.** The login link opens the
[Backoffice sign-in page](http://localhost:8002/login). After sign-in, the
username replaces **Login** and links back to the Backoffice. The input hint
shows `Logged in as: Admin` for a user named Admin. Signing in does not grant
the assistant any additional permissions.

The site checks `/session-user` when the page appears or regains focus. Nginx
forwards this request to the Backoffice, which returns the username or `null`.
If that check fails, the site keeps the guest view and questions still work.
Use `localhost` for both pages so the browser uses the same session cookie.
The login link in [`index.html`](index.html) uses the default Backoffice port
`8002`. If you change `BACKOFFICE_PORT`, update that link too.

## Ask a question

Type a question or choose a **Try asking** example. Each example fills the
input and selects the first placeholder for editing. **Enter** sends the
question and **Shift+Enter** adds a line. The examples disappear while the
request is active. Three dots show progress and stay still when reduced motion
is enabled.

Try **I need 2 keyboards. Which branches can supply them?** If several models
match, select a product button or type a reply. The assistant keeps the
quantity for that request. During clarification, the conversation shows the
question once. The blue summary appears with the final response.

Order summaries use product names where available. Collection and shortage
tables include SKUs so similar products are easy to tell apart. Short answers
use only the space they need. Long answers scroll with the page. On a phone,
swipe a wide table sideways to see the remaining columns, including **Shortfall**.

| Control | What happens |
| --- | --- |
| **Change my request** | Reopens the input for a correction in the same session. |
| **Start new question** | Clears the previous answer, restores the examples and starts a fresh session on the next submission. |
| **Start over** | Clears an active request, including any clarifications and selections. |
| **Cancel** | Stops reading the current response, discards the session and restores the original question for editing. Ollama may continue processing briefly. |

### Response statuses

The text beside each coloured dot explains what to do next. The website uses
the [service's status and reason fields](../ai_service/README.md#responses-and-errors)
to distinguish input problems from failed lookups.

| Status | Indicator | What to do |
| --- | --- | --- |
| Answer ready. | Green | Review the result. A verified shortage is a valid answer. |
| More details needed. | Blue | Select a model or supply the missing detail. |
| Please check your request. | Amber | Correct the code, branch or quantity in the same request. |
| Request not supported. | Amber | Ask about current inventory or collection options. |
| Service temporarily unavailable. | Red | Retry the request. If it persists, check the services below. |
| Information unavailable. | Amber | The service supplied no specific reason. Review the message or rephrase the question. |

## Sessions and streaming

[`api.js`](api.js) generates a random visitor ID per page. Each independent
question gets a new ADK session. Only clarifications and corrections reuse
that session. Reset requests deletion of the previous session. A failed
deletion is reported and the next question still starts fresh. The browser
keeps no persistent chat history. Closing the page triggers best-effort cleanup,
so an interrupted connection can leave a session in the `agent_sessions` volume.

| Browser request | Purpose |
| --- | --- |
| `POST /ai/apps/my_agent/users/{userId}/sessions` | Create a session for a new question. |
| `POST /ai/run_sse` | Submit a question or follow-up and read Server-Sent Events (SSE). |
| `DELETE /ai/apps/my_agent/users/{userId}/sessions/{sessionId}` | Release a session on reset or page exit. |

[`nginx.conf`](nginx.conf) strips the `/ai/` prefix and removes browser cookies
before proxying to `http://ai-service:8000`. It preserves the browser's host
and port for same-origin checks. ADK has no published host port in Compose.
HTTP requests with SSE let the site show progress as tools run without keeping
a two-way WebSocket connection open.

[`panel.js`](panel.js) waits for the stream to finish before enabling the next
action. The client prefers the `present_response` tool result and can display
a complete plain-text reply as a fallback. An interrupted stream with only draft text
restores the question for retry and clears stale choices. [`markdown.js`](markdown.js)
builds headings, lists and tables using DOM text nodes. Raw HTML stays text.

## Verification

### Manual checks

Use **Start new question** or **Start over** between independent checks.
The expected quantities below assume the original sample stock. See the
[AI service examples](../ai_service/README.md#supported-questions) for more
catalogue, stock and order queries.

| Try this | Check the result |
| --- | --- |
| Give me details about HB-KBD-4101. | The main answer shows Mechanical Keyboard EN and its catalogue details. |
| What products are in stock in Geelong? | The table shows the keyboard and monitor, with 5 of each. |
| Where can I collect 7 HB-MON-2102 and 4 HB-LAP-1001? | Two branches supply 7 monitors in a 5 + 2 split. The laptop shortfall is 4. |
| I need 2 keyboards. Which branches can supply them? | Select a model and check that the request keeps the quantity of 2. |
| Which branches have HB-FAKE-9999 in stock? | The assistant asks for a corrected SKU or product name. |
| I need 2.5 mechanical keyboards. | The assistant asks for a whole number of at least 1. |
| Reserve 2 monitors for me at Geelong. | The assistant explains the reservation limit and offers an availability check. |

### Automated checks

The [browser test](tests/panel.test.cjs) uses a local test server. It covers
the guest and signed-in views, corrections, session cleanup, cancellation,
status indicators, interrupted streams, safe formatting and responsive layout.
Use Node.js 22 or newer and an installed Chrome or Chromium binary. Docker
and Ollama can be offline for this test.

```bash
BROWSER_BIN=/path/to/chrome-headless-shell node --test client_web/tests/panel.test.cjs
```

Replace the example path with the browser executable. Without `BROWSER_BIN`,
Node skips the test. The harness runs headless with `--no-sandbox` against its
local test server. Set `PANEL_SCREENSHOT_DIR` to an existing directory to save
desktop and mobile screenshots.

The [proxy tests](../ai_service/tests/test_web_proxy.py) require the running
Compose stack. They check session creation through `localhost` and `127.0.0.1`
and rejection of a foreign origin. Set `WEB_TEST_PORT` to match `WEB_PORT`
when using a custom port.

```bash
python3 -m unittest discover -s ai_service/tests -p test_web_proxy.py -v
```

## Development and troubleshooting

- **Website changes** — Edit [`index.html`](index.html), [`assistant.css`](assistant.css)
  or the JavaScript modules. Keep assistant-specific styles in `assistant.css`
  so the shared [`style.css`](style.css) stays consistent with the Backoffice.
  Rebuild with `docker compose up -d --build client-web`.
- **Cached assets** — Nginx asks the browser to revalidate static files.
  For changed CSS and JavaScript, use the first 12 characters of each file's
  SHA-256 hash as its `?v=` value. Update imports in `panel.js` before updating
  the script and stylesheet references in `index.html`.
- **Slow or failed requests** — The proxy waits up to five minutes between
  upstream reads. Check `docker compose logs --tail 100 client-web ai-service mcp-server`
  and the [Ollama connection check](../ai_service/README.md#troubleshooting).
- **Live Server** — Ports `5500` and `5501` send questions directly to local
  ADK at `http://127.0.0.1:8000`. Use the [Python development command](../ai_service/README.md#python-development-outside-docker)
  with the matching browser origin. Use Compose to test the Nginx proxy and
  Backoffice username display.
- **Stopping** — Run `docker compose down` to keep the database and ADK
  session volumes. Native Ollama runs separately.
