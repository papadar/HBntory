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
to ADK. Streaming proxy buffering is disabled so replies can appear as they
arrive. Docker service names are only used inside the private container network.
ADK has no published host port in this setup; its API is reachable through
Nginx. The proxy preserves the browser's Host header including its port so
ADK's same-origin validation succeeds. Model configuration belongs to the AI
service, not the website.

To check browser-style session requests for both localhost addresses and
verify foreign origins are rejected (with Compose running):

```bash
python3 -m unittest discover -s ai_service/tests -v
```

Set `WEB_TEST_PORT` if testing a port other than 8080.

The proxy waits up to five minutes between upstream reads to allow a cold
model to load. A server error appears in the conversation; inspect details with:

```bash
docker compose logs --tail 100 client-web ai-service mcp-server
```

## Editing and stopping

Rebuild after editing website files:

```bash
docker compose up -d --build client-web
```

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

Product lookup is supported by the agent's MCP tools. Homepage stock examples
require stock tools that are not implemented yet. Login and admin pages are
interface placeholders; packaging them does not implement authentication,
permissions or stock management. This setup is not intended for public hosting.
