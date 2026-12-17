# HBntory

An inventory management system for a retail company with several branches.

- **Backoffice:** staff sign in to manage users (admin) or their branch's stock (common users).
- **Public chat page:** anyone can ask about products and stock in plain language, for example
  *"Which branch has the student laptop?"* or *"I want 3 laptops and 2 keyboards, where should I go?"*.
  An AI agent answers using only real data from our tools.

Product details (names, prices, descriptions) come only from the provided
[Holberton Product API](https://github.com/hbtn-edu/hbntory-products-api). Our database stores
users, branches and stock quantities by SKU, never product details.

## Architecture

```text
Internal user ──▶ Backoffice (Flask) ──read/write──▶ PostgreSQL ◀──read-only── Product MCP Server
                        │                                                        │        ▲
                        └──────────── REST GET ──▶ Product API ◀── REST GET ─────┘        │ MCP
                                                                                          │
Anonymous user ──▶ Client Web (nginx) ──/ai/──▶ AI Query Service (ADK agent) ─────────────┘
                                                        │
                                                        └──▶ Ollama (on your computer)
```

The AI never calls the Product API or the database directly: every lookup goes through
the six tools of the Product MCP Server.

| Service | Owner | Built with | Address |
| --- | --- | --- | --- |
| `backoffice` | Aladar | Flask, Jinja2, SQLAlchemy, Flask-Login, Argon2id | http://localhost:8002 |
| `db` | Aladar | PostgreSQL 16 | localhost:5432 |
| `product-api` | Holberton (set up by Lucas) | Provided Python app | http://localhost:5001 |
| `mcp-server` | Lucas | MCP Python SDK 2.x, httpx, psycopg | http://localhost:8001/mcp |
| `ai-service` | Tyren | Google ADK, LiteLLM | internal only (through nginx) |
| `client-web` | Tyren | HTML/CSS/JS, nginx | http://localhost:8080 |

Every port is bound to `127.0.0.1`, so the services are reachable from your own
computer only. The model runs in native Ollama on your computer so it can use your GPU.

## Quick start

### 1. Prerequisites (once)

- **Docker Desktop.** On Windows with WSL: **Settings → Resources → WSL integration**,
  turn on your distro, then restart the terminal.
- **Ollama** installed on your computer, with the agreed model:
  ```bash
  ollama pull qwen3.5:4b
  ```
  Ollama may be installed in Windows or inside WSL; run the command where it's installed.
  Docker must be able to reach it: see [ai_service/README.md](ai_service/README.md).
- **Python 3 with venv** (for the seed script and tests). On Ubuntu/WSL: `sudo apt install python3-full`.

### 2. Settings

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_hex(32))"   # paste as BACKOFFICE_SECRET_KEY
```

Edit `.env`: set your own passwords (`POSTGRES_PASSWORD`, `ADMIN_PASSWORD`,
`MCP_DB_PASSWORD`) and `BACKOFFICE_SECRET_KEY`. Never commit `.env`; it's in `.gitignore`.
Keep `MCP_DB_PASSWORD` free of single quotes.

### 3. Start everything

```bash
docker compose up -d --build
docker compose ps          # all six services should show "healthy"
```

On first start the database creates its tables and the MCP server's read-only user automatically.

### 4. Load starting data

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backoffice/requirements.txt
python backoffice/db/seed.py      # Admin user, user types, 2 branches, stock for every product
```

Products come from the Product API, so start it before seeding. Stock is ours: the seed
gives every active product 1-10 units, leaves some products in stock at one branch only,
and stocks at least 6 laptops. Staff change stock through the Backoffice.

### 5. Use it

1. **Backoffice:** http://localhost:8002. Sign in as `admin` with your `ADMIN_PASSWORD`,
   then create a staff user for a branch.
2. Sign in as that user and **change stock**. The seed has already stocked every product;
   added SKUs must exist in the Product API (for example `HB-LAP-1001`, `HB-KBD-4101`).
3. **Chat:** http://localhost:8080. Ask *"Which branch has stock of HB-LAP-1001?"*.
   The first answer is slower while Ollama loads the model.

Stop with `docker compose down`. Add `-v` only to delete all database data and start fresh.

> **Developer shortcut:** the seed already gives every product some stock. To repeat the
> MCP server's recorded tests exactly, load `product_mcp_server/db/test_stock.sql` instead
> (3 branches, 14 stock rows with fixed quantities). It overwrites those rows, and reseeding
> won't put them back: start fresh with `docker compose down -v` to return to seeded stock. See [product_mcp_server/README.md](product_mcp_server/README.md).

## Database initialisation

1. **Tables and the read-only user are created automatically** the first time the
   `db` container starts with an empty volume. `db.Dockerfile` copies in
   `backoffice/db/schema.sql` (tables, indexes, trigger) and
   `product_mcp_server/db/02-mcp-readonly-user.sh` (the MCP server's read-only login).
2. **Starting data is loaded by hand** with `python backoffice/db/seed.py` (step 4 above):
   the user types, the `admin` user (password from `ADMIN_PASSWORD`, hashed with Argon2id),
   two branches and stock for every active product. The Product API must be running.
   It's safe to run again.
3. **After a schema change**, either keep your data by applying the files in
   `backoffice/db/migrations/` in order (see [backoffice/README.md](backoffice/README.md)),
   or start fresh: `docker compose down -v` (deletes all database data),
   `docker compose up -d --build`, then run the seed again.

## Running each service

`docker compose up -d --build` starts all six. To work on one service, rebuild and
restart just that one, and read its logs:

```bash
docker compose up -d --build <service>
docker compose logs -f <service>
```

| Service | Starts after | Check it's working | Details |
| --- | --- | --- | --- |
| `db` | nothing | `docker compose ps` shows healthy | [backoffice/README.md](backoffice/README.md) |
| `product-api` | nothing | http://localhost:5001/health | [Holberton repo](https://github.com/hbtn-edu/hbntory-products-api) |
| `mcp-server` | `db`, `product-api` healthy | MCP Inspector at http://localhost:8001/mcp | [product_mcp_server/README.md](product_mcp_server/README.md) |
| `backoffice` | `db` healthy | http://localhost:8002 | [backoffice/README.md](backoffice/README.md) |
| `ai-service` | `mcp-server` healthy | a question on the chat page | [ai_service/README.md](ai_service/README.md) |
| `client-web` | `ai-service` healthy | http://localhost:8080 | [client_web/README.md](client_web/README.md) |

Each README also explains running that service directly with Python while developing.

## Using the Client Web Interface

Open http://localhost:8080, type a question and press Enter (Shift+Enter for a new line).
The three **Try asking** bubbles fill in example questions. Questions it can answer include:

- *"Give me details about product HB-LAP-1001."*
- *"Which branch has stock of the student laptop?"*
- *"What products can I find in Geelong?"*
- *"If I want to buy 3 laptops, 2 keyboards and 4 mice, which branch or branches should I visit?"*

If a product name matches several models, the assistant shows buttons to choose one
and keeps your quantities. After an answer, **Change my request** corrects it in
context and **Start new question** starts fresh. **Cancel** stops a reply in progress.
It only answers from real product and stock data, and declines questions unrelated to
HBntory inventory.

## Main technical decisions

The full reasoning, trade-offs and alternatives are in the [decision record](docs/decision-record.md).

| Area | Decision |
| --- | --- |
| Product data | Only from the Product API; our database stores SKUs, never product details |
| Database | PostgreSQL, accessed by the Backoffice through SQLAlchemy |
| Backoffice | Server-rendered Flask + Jinja2 pages with HTML form posts |
| Passwords | Argon2id |
| Roles | Admin manages users; common users (manager, staff) manage their own branch's stock |
| AI access to data | Our own MCP server with six purpose-built tools; read-only database user |
| AI ↔ MCP | MCP over streamable HTTP, separate containers |
| Chat ↔ AI | ADK API server through nginx, with chat sessions and streamed replies |
| AI framework and model | Google ADK + LiteLLM, one agent, local Ollama with qwen3.5:4b |
| Order planning | Worked out in the MCP server's code, not by the model |
| Deployment | Every service in its own container; ports bound to 127.0.0.1 |

## Known limitations

- **Local model:** each person must install Ollama, download the model and check it uses
  their GPU. Answers are slower on CPU, and the first answer is slow while the model loads.
  A small model can occasionally misread a question; tool data keeps answers factual.
  The Mac setup is untested.
- **Seeding is manual:** `seed.py` must be run after the database is created.
- **Roles:** the schema has manager and staff types, but both behave as common users.
- **Branches** come from the seed only; there's no screen to add or edit them.
- **Order plans** keep visits low but aren't guaranteed to be the absolute minimum.
- **Chat sessions** are stored in the `agent_sessions` volume; a crashed browser can leave
  an unused session behind.
- **Local use only:** no HTTPS and every port is bound to 127.0.0.1. Not set up for public hosting.
- **Testing:** the Backoffice, AI service, website proxy and chat panel have automated tests; the MCP
  server and the agent's answers were tested manually (results in each README).

## Optional features implemented

- **Streamed replies:** answers appear as they're generated (server-sent events), rather than all at once
- **Follow-up questions:** chat sessions let the assistant ask which product you mean, with choice buttons, and let you correct a request in context
- **Split-order planning:** if no single branch has enough of a product, the plan combines branches with exact quantities
- **Product names in the Backoffice stock view**, read live from the Product API
- **Shared look:** the Backoffice uses the same styling as the public site
- **Local time display:** Backoffice times shown in the viewer's own time zone
- **Defence in depth:** read-only database user for the AI path, identifier allow-list, localhost-only ports, non-root containers

## What each role can do

| Role | Can | Can't |
| --- | --- | --- |
| Admin | List, create, modify and soft-delete users; change passwords and branches | Touch stock |
| Common user (manager, staff) | View, add and remove stock for their own branch | Manage users or other branches |
| Anonymous visitor | Ask the chat about products, stock and where to buy | Change anything |

All checks run on the server: a wrong role gets 403. Stock can never go below 0.

## Repository structure

```text
HBntory/
├── ai_service/           AI Query Service: ADK agent and its tests
├── backoffice/           Backoffice app, database schema, seed script and tests
├── client_web/           Public chat page and nginx config
├── product_mcp_server/   MCP server, read-only user script, test stock
├── docs/                 Project documentation
├── db.Dockerfile         Database image: schema + read-only user
├── docker-compose.yml    Runs every service together
└── .env.example          Settings template (copy to .env)
```

Each component has its own README with full details:

| README | Covers |
| --- | --- |
| [backoffice/README.md](backoffice/README.md) | Database setup, roles, routes, tests, upgrading an existing database |
| [product_mcp_server/README.md](product_mcp_server/README.md) | The six tools, error codes, security, test results |
| [ai_service/README.md](ai_service/README.md) | Ollama setup per OS, GPU check, AI settings |
| [client_web/README.md](client_web/README.md) | Chat panel behaviour, request flow, UI tests |

## Testing

| What | Command |
| --- | --- |
| Backoffice unit tests | `cd backoffice && python -m unittest discover -s tests -v` |
| AI service unit tests (needs `ai_service/requirements.txt`) | `python -m unittest ai_service.tests.test_panel ai_service.tests.test_errors -v` |
| Website proxy checks (Compose running) | `python3 -m unittest discover -s ai_service/tests -p test_web_proxy.py -v` |
| Chat panel browser test | `BROWSER_BIN=/path/to/chrome-headless-shell node --test client_web/tests/panel.test.cjs` |
| MCP tools by hand | `npx @modelcontextprotocol/inspector`, then connect to `http://localhost:8001/mcp` (Streamable HTTP) |
| Read-only user is locked | `docker compose exec db psql -U hbntory_readonly -d hbntory -c "SELECT * FROM users;"` gives permission denied |
| Whole system | Add stock as a staff user in the Backoffice, then ask the chat *"Which branches have HB-LAP-1001?"*; the answer should include the stock you added |

## Security

- Passwords hashed with **Argon2id**; sessions via Flask-Login; CSRF-protected forms
- Failed sign-ins are **rate limited** per IP address and username; usernames are stored in lowercase
- Role checks on the server for every request
- The MCP server reads the database as a **read-only user** limited to `branches` and `branch_stock`
- Parameterised SQL everywhere; product identifiers checked against an allow-list
- Secrets only in `.env`, never in Git
- Every service bound to `127.0.0.1`; containers run as non-root users

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `docker: command not found` in WSL | Turn on WSL integration in Docker Desktop and restart the terminal |
| `backoffice` won't start | Set `BACKOFFICE_SECRET_KEY` in `.env` |
| Chat says model not found | Run `ollama pull qwen3.5:4b` where Ollama is installed |
| Chat can't reach Ollama | See the Ollama network settings in [ai_service/README.md](ai_service/README.md) |
| Stock answers are empty | Start the Product API, then run the seed (step 4) |
| `role "hbntory_readonly" does not exist`, or a missing column | The database predates a schema change: apply `backoffice/db/migrations/`, or `docker compose down -v`, start again and reseed |
| `pip` says "externally managed environment" | Install `python3-full`, delete `.venv` and create it again |
| MCP Inspector gives a `stripVTControlCharacters` error | Use a newer Node.js: `nvm install --lts && nvm use --lts` |

## Team

- **Aladar Apponyi:** Backoffice and database
- **Lucas Fisher:** Product API setup, Product MCP Server, Docker setup
- **Tyren Howarth:** AI Query Service and client web interface

Holberton School project.
