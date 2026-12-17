# HBntory AI Query Service

The AI Query Service answers questions about products, prices, branch stock and
collection plans for the [web client](../client_web/README.md). It runs
independently of the Backoffice. Anyone can ask a question. The assistant has
read-only access to inventory.

**Local verification on 16 December 2026** — All 48 AI service tests passed.
The four [example questions](#supported-questions) also returned the expected
results through the local website. This setup is for development and the
team demonstration.

## Start the service

Run commands from the repository root. Install Docker Compose and native
Ollama on the host. The `ai-service` container runs Google's Agent Development
Kit (ADK), LiteLLM and the Model Context Protocol (MCP) client. Ollama runs
the model on the host.

1. For a new checkout, copy [`.env.example`](../.env.example) to `.env` and
   set the database and MCP passwords, `ADMIN_PASSWORD` and `BACKOFFICE_SECRET_KEY`.
   Keep existing credentials if you already have a working database.
2. Start Ollama and download the default model once with `ollama pull qwen3.5:4b`.
   If you set `OLLAMA_MODEL`, download that model instead.
3. Start the stack and check its status.

```bash
docker compose up -d --build --wait
docker compose ps
```

On an empty database volume, Compose initialises the schema and the MCP
database role. Follow the [sample data instructions](../backoffice/README.md#setup)
to load branches and stock separately.

Open [the inventory assistant](http://localhost:8080) and try a question below.
The first response may take longer while Ollama loads the model. On the host,
run `ollama ps` while the model is loaded. Check the processor and context
columns against the team's demo target of GPU acceleration and a 16,384-token
context. Check each presentation machine separately.

## Supported questions

These examples use the [development seed](../backoffice/db/seed.py). The
quantities describe freshly seeded data. Answers reflect current stock.

| Ask the assistant | Expected result with sample stock |
| --- | --- |
| Which branches have HB-LAP-1001 in stock and how many? | Melbourne CBD has 9 and Geelong has 8, for a total of 17. |
| Which branches have HB-MON-2102 in stock and how many? | Melbourne CBD has 1. Geelong carries it but is sold out. |
| What products are in stock in Geelong? | Geelong has 36 products in stock, including both laptops. |
| Where can I collect 3 HB-MON-2102, 2 HB-KBD-4101 and 4 HB-LAP-1001? | One branch can supply the keyboards and laptops. Only 1 monitor is in stock, so the monitor shortfall is 2. |
| Give me details about HB-KBD-4101. | The catalogue entry for Mechanical Keyboard EN, including its price, description and supplier when available. |

For a split collection, ask **Where can I collect 12 HB-LAP-1001 and 2 HB-MON-2102?**
With the same data, the plan assigns 9 laptops to Melbourne CBD and 3 to Geelong.
The shortage table lists the monitors separately (2 wanted, 1 available). A plan describes availability
at lookup time. It does not reserve products or guarantee the fewest trips.

## How the service gets its answers

```text
Web client → Nginx → ADK agent (my_agent)
                       ├─ LiteLLM → Ollama on the host
                       └─ Product MCP Server
                            ├─ Product API → catalogue, details and prices
                            └─ PostgreSQL → branches and stock quantities
```

### Why stock queries go through MCP

The team extended the [Product MCP Server](../product_mcp_server/server.py)
with fixed stock queries. This keeps product and stock lookups behind one
interface and avoids a second database integration. The AI container needs
no database credentials and the agent cannot submit arbitrary SQL. The
[MCP database role](../product_mcp_server/db/02-mcp-readonly-user.sh) has
`SELECT` access to `branches` and `branch_stock`. Product details come from
the external Product API. The service joins names to stock results by SKU.

| MCP tool | Purpose |
| --- | --- |
| `list_products` | Search the catalogue and find candidate models. |
| `get_product` | Retrieve details by product ID or SKU and verify unfamiliar codes. |
| `list_branches` | Resolve branch names and suggest available branches. |
| `get_stock_by_product` | Check quantities for a SKU across branches. |
| `get_stock_by_branch` | List a branch's products, excluding zero stock by default. |
| `find_branches_for_order` | Calculate complete, split or partial collection plans and shortages. |

### Request boundaries and checks

The browser creates a new anonymous ADK session for each independent question.
Clarifications and **Change my request** stay in that session. The service clears
previous stock results at the start of each turn. **Start new question** discards
the old context. See
[session handling](../client_web/README.md#sessions-and-streaming) for cleanup.

- [`agent.py`](my_agent/agent.py) configures the model, limits the agent to
  inventory tools and directs it to decline unrelated questions.
- [`panel.py`](my_agent/panel.py) records tool results for the current turn.
  For “I need 2 keyboards”, the assistant can offer catalogue-backed model
  choices while keeping the requested quantity. A final inventory answer
  requires a successful inventory lookup during that turn.
- [`errors.py`](my_agent/errors.py) checks for invalid quantities and
  unsupported actions. If a branch lookup fails because the name is unknown,
  the service requests available branch names. It also verifies unfamiliar
  SKUs before stock checks to distinguish unknown products from sold-out items.
- [`orders.py`](my_agent/orders.py) checks positive whole quantities and
  verifies that the plan covers every submitted line. Separate order lookups
  can trigger a combined check. An incomplete plan produces an error.
- [`presentation.py`](my_agent/presentation.py) formats catalogue details and
  stock tables. If the optional catalogue lookup for branch stock fails,
  verified quantities and SKUs remain visible.

The model still interprets free text and corrections. The order checks can
verify only the lines the model sends to the tool. Review the summary when
testing a complex order.

### Responses and errors

The local `present_response` tool returns a `panel` object. Its `status`
controls whether the website requests a reply or shows a final result.
`message` contains the answer, `summary` describes the request, and `choices`
contains catalogue names and SKUs. The service adds a `reason` for recognised
problems. The [website status table](../client_web/README.md#response-statuses)
shows the corresponding labels.

| Scenario | Status | Reason when present |
| --- | --- | --- |
| Verified result, including a shortage | `answer` | — |
| Missing model, quantity or branch | `clarification` | — |
| Unknown SKU, invalid identifier or invalid quantity | `clarification` | `invalid_input` |
| Stock edits, reservations, shipment dates or unrelated questions | `unavailable` | `unsupported` |
| Failed lookup, timeout or unverifiable plan | `unavailable` | `service_error` |

A failed required lookup remains a failure for that turn. The next reply
starts a fresh check. If the model returns plain text, the service can reuse
a verified order or make another model call to classify the response. This
can add latency. If classification fails, the service reports the failure.

### Client communication choice

Each question or clarification is an HTTP POST. The ADK `/run_sse` endpoint
streams Server-Sent Events (SSE) back on that response. This lets the browser
show progress during tool calls. Only the server needs to stream updates, so
a persistent two-way WebSocket connection would add unnecessary complexity.

## Configuration

[Compose](../docker-compose.yml) passes the following settings to `ai-service`.
Use the root `.env` for overrides. The default MCP URL is fixed in Compose.
ADK uses the `agent_sessions` volume and model files stay on the host.

| Setting | Compose default | Purpose |
| --- | --- | --- |
| `OLLAMA_MODEL` | `qwen3.5:4b` | Locally downloaded model |
| `OLLAMA_BASE_URL` | `http://host.docker.internal:11434` | Host Ollama address from Docker |
| `MCP_SERVER_URL` | `http://mcp-server:8001/mcp` | Inventory tools on the Compose network |
| `AGENT_CONTEXT_LENGTH` | `16384` | Positive context size passed as `num_ctx` |
| `AGENT_TEMPERATURE` | Unset | Optional sampling temperature |
| `AGENT_MAX_OUTPUT_TOKENS` | Unset | Optional output limit |
| `AGENT_SEED` | Unset | Optional generation seed |
| `OLLAMA_KEEP_ALIVE` | Unset | Optional model residency, e.g. `30m` |

The context includes instructions, conversation and tool results. The agent
sets it per request, leaving other Ollama clients' settings alone. A small
output limit can truncate tool calls. Response wording and speed can vary
between machines.

## Troubleshooting

Container health checks cover the Product API, MCP listener and ADK HTTP
server. To check whether the AI container can reach Ollama and see the
installed model, run the following command.

```bash
docker compose exec ai-service python -c 'import os, urllib.request; print(urllib.request.urlopen(os.environ["OLLAMA_BASE_URL"] + "/api/tags", timeout=10).read().decode())'
```

If the connection fails, check `OLLAMA_BASE_URL` and the host listener.
Inside the container, `localhost` refers to the container itself. Compose
provides a host gateway for `host.docker.internal`. The browser never calls
Ollama directly.

If you need to change the listener, restrict access to the local Docker
connection. A wildcard listener such as `0.0.0.0:11434` can accept connections
from the LAN. Keep the port private.

- On Windows, quit Ollama from the system tray, set the `OLLAMA_HOST` user
  environment variable to the listener address and relaunch Ollama.
- On macOS, run `launchctl setenv OLLAMA_HOST "0.0.0.0:11434"` and reopen Ollama.
- On Linux with systemd, run `sudo systemctl edit ollama` and add the override
  below. Then run `sudo systemctl daemon-reload` and `sudo systemctl restart ollama`.

```ini
[Service]
Environment="OLLAMA_HOST=0.0.0.0:11434"
```

See the [Ollama FAQ](https://docs.ollama.com/faq) and
[GPU guide](https://docs.ollama.com/gpu) for platform details. If port 8001
is occupied, check for a standalone MCP server. For lookup failures, inspect
`docker compose logs --tail 100 ai-service mcp-server`.

## Tests and development

### Python development outside Docker

The tests simulate inventory tool responses and run without Docker or Ollama.
Use your existing virtual environment or create one with Python 3.12 to match
the [Dockerfile](Dockerfile). Skip the first command if `.venv` already exists.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r ai_service/requirements.txt -c ai_service/requirements.lock
python -m unittest ai_service.tests.test_panel ai_service.tests.test_errors -v
```

To run the agent directly, keep Ollama and the MCP server running. The example
allows a Live Server page at `http://127.0.0.1:5500`. Match the origin to the
actual browser address. Process environment variables take precedence over
the root `.env`.

```bash
OLLAMA_BASE_URL=http://localhost:11434 MCP_SERVER_URL=http://localhost:8001/mcp \
  adk api_server --port 8000 --allow_origins http://127.0.0.1:5500 --reload_agents ai_service
```

For full integration, use the [web client tests](../client_web/README.md#verification)
with Compose. Rebuild after agent or dependency changes with
`docker compose up -d --build ai-service`. For environment changes, run
`docker compose up -d`. Stop the stack with `docker compose down` to keep the
database and session volumes. Native Ollama runs separately.

When updating dependencies, regenerate [`requirements.lock`](requirements.lock)
with `python -m pip freeze` from a clean, tested Python 3.12 environment.
Image tags and the external Product API source can still change between builds.
