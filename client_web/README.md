# HBntory Web Client

Nginx serves the files in `client_web/` and proxies AI requests to the ADK
container. This replaces Live Server for integrated testing and the local
presentation. Docker is assumed to be installed.

## Start and open

Complete the [AI service setup](../ai_service/README.md), including native
Ollama, the model download and GPU verification. From the repository root:

```bash
docker compose up -d --build
```

Open **http://localhost:8080**. No Live Server or separate ADK terminal is needed.
The website binds to loopback for access from this computer only.

| Setting | Value |
| --- | --- |
| Root `.env` host port | `WEB_PORT=8080` (default) |
| Container web port | `80` |
| Browser AI prefix | `/ai/` |
| Internal ADK address | `http://ai-service:8000` |

Change `WEB_PORT` if 8080 is in use, then run `docker compose up -d` and open
the new port. Browser JavaScript does not read `.env`; Compose uses that file
to configure services.

## Request flow

```text
Browser -> Nginx -> ADK agent -> native Ollama
                           -> MCP -> Product API
```

The browser creates an ADK session through `/ai/apps/my_agent/users/.../sessions`
and sends questions to `/ai/run_sse`. Nginx removes `/ai/` and forwards requests
to ADK. Streaming proxy buffering is disabled so progress updates can appear
as they arrive. Docker service names are only used inside the private container network.
ADK has no published host port in this setup; its API is reachable through
Nginx. The proxy preserves the browser's Host header including its port so
ADK's same-origin validation succeeds. Model configuration belongs to the AI
service, not the website.

## Using the assistant panel

The homepage has one panel containing the question, response and input. Long
answers scroll inside it. The three **Try asking** bubbles fill an editable
question without submitting it. Enter sends the question; Shift+Enter adds a line.

When a product name is ambiguous, select a product button or type a clarification.
The original quantities and selections stay with that request. Choices come from
catalog results. The three example bubbles hide while a request is active.
Three dots animate beside the assistant's message label throughout processing
and stop when a response is ready, cancelled or interrupted. Reduced-motion
preferences keep the dots static.

After a final answer:

- **Start new question** clears the panel, restores the examples and starts fresh
  AI context without a page reload.
- **Change my request** opens the input for a correction using the current context.

**Start over** also resets an active clarification. **Cancel** stops reading an
in-flight response, discards its context and restores the original question for
editing. It does not guarantee that native Ollama immediately stops computing.
Requests use a random anonymous visitor ID per page, not a shared user account.
Reset deletes the old ADK session through the API; a deletion failure is reported
while the next question still uses a fresh session. On page exit deletion is
best effort. There is no browser-persisted chat history; an unexpected browser or
network failure can leave an abandoned server session in the ADK volume.

The service sends explicit panel states and catalog-backed choices through a
`present_response` tool result in the SSE stream. The client waits for the finished
turn before enabling choices or answer actions. A complete text reply from an
older agent remains readable with a manual Start over control. If a stream ends
with only draft text, the panel restores the input for retry and clears stale
choices. It never displays the draft as a stock answer.
Markdown headings, bold text, inline code, lists and tables are rendered with DOM
text nodes. Raw HTML is displayed as text, and no model HTML is executed.

The client communicates through HTTP POST with SSE responses, not WebSockets.
Individual requests and one-way response streaming cover this interface without
a persistent bidirectional connection. See the [AI service documentation](../ai_service/README.md)
for supported questions, request boundaries and tool behavior.

## UI verification

The browser checks use a fake local ADK server to exercise clarification buttons,
retained context for corrections, fresh sessions and deletion on reset, request
errors, cancellation, fragmented and incomplete SSE, legacy text replies,
safe Markdown and mobile layout. They do
not need Docker or Ollama. Use Node 22+ and a compatible installed Chrome/Chromium
binary (including its OS libraries):

```bash
BROWSER_BIN=/path/to/chrome-headless-shell node --test client_web/tests/panel.test.cjs
```

The browser runs headless without the OS sandbox for this local test harness.
Without `BROWSER_BIN` the test is explicitly skipped. Set `PANEL_SCREENSHOT_DIR`
to an existing directory to save desktop and mobile screenshots during the test.

To check browser-style session requests for both localhost addresses and
verify foreign origins are rejected (with Compose running):

```bash
python3 -m unittest discover -s ai_service/tests -p test_web_proxy.py -v
```

Set `WEB_TEST_PORT` if testing a port other than 8080.

The proxy waits up to five minutes between upstream reads to allow a cold
model to load. A server error appears in the conversation; inspect details with:

```bash
docker compose logs --tail 100 client-web ai-service mcp-server
```

## Editing and stopping

`panel.js` manages the controls and conversation. `api.js` manages the ADK
session and response stream. `markdown.js` renders the answer using DOM text nodes.

Rebuild after editing website files:

```bash
docker compose up -d --build client-web
```

Static files use `Cache-Control: no-cache` so the browser revalidates them after
a rebuild. The homepage also versions its stylesheet and script URLs to bypass
older cached copies. Use the first 12 characters of each file's SHA-256 hash
for its `v` value. Update changed imports in `panel.js` first, then update
the script and stylesheet references in `index.html`.

For direct Python development, the JavaScript also supports Live Server ports
5500 and 5501, connecting to local ADK at `http://127.0.0.1:8000`. Use the
[development command](../ai_service/README.md#python-development-outside-docker)
with CORS enabled. Other ports use the `/ai/` proxy.

To stop Compose services while retaining database data and ADK sessions:

```bash
docker compose down
```

This does not stop native Ollama. Do not add `-v` unless intentionally deleting
persistent data.

## Current feature limits

Product lookup and the homepage stock examples are supported by the agent's
MCP tools. Order suggestions can split product quantities across branches and
report shortages when combined stock is insufficient. The homepage's Login link
opens the Backoffice sign-in page at http://localhost:8002/login. `login.html`
and `admin.html` in this folder are no longer linked from the homepage; they are
static placeholders and do not implement authentication, permissions or stock
management. This setup is not intended for public hosting.
