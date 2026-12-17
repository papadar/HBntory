# HBntory Product MCP Server

The bridge between the AI agent and HBntory's data. The AI Query Service calls
these MCP tools; the tools read product data from the external Product API and
branch stock from PostgreSQL (read-only), then return clear JSON results.
The agent never calls the Product API or the database directly.

```
AI Query Service ──MCP (Streamable HTTP)──▶ Product MCP Server ──REST GET──▶ Product API
                                                   │
                                                   └──SQL, read-only user──▶ PostgreSQL
```

- **Transport:** Streamable HTTP at `http://mcp-server:8001/mcp` (inside Docker)
  or `http://localhost:8001/mcp` (from your computer)
- **SDK:** official MCP Python SDK 2.x (`MCPServer`; older tutorials call it `FastMCP`)

## Files

| File | Purpose |
| --- | --- |
| `server.py` | The MCP server and its six tools |
| `requirements.txt` | Pinned libraries: `mcp`, `httpx`, `psycopg[binary]`, `pydantic` |
| `Dockerfile` | Builds the server image (runs as a non-root user) |
| `db/02-mcp-readonly-user.sh` | Creates the read-only database user on first database start |
| `db/test_stock.sql` | Test stock data for development (run by hand) |

## Tools

Every tool returns a JSON object. On failure it contains `error` (a short code)
and `message` (a sentence the agent can pass on) instead of crashing.

### Product tools (Product API)

| Tool | Input | Returns |
| --- | --- | --- |
| `list_products` | `search` (text, optional), `include_discontinued` (true/false, default false) | `count` and `products`: each with `id`, `sku`, `name`, `category`, `brand`, `unit_price`, `currency` |
| `get_product` | `product_id_or_sku` (required): a number such as `1` or a SKU such as `HB-LAP-1001` | Every field the API has for that product, including description, tags and supplier |

### Stock tools (database, read-only)

| Tool | Input | Returns |
| --- | --- | --- |
| `list_branches` | none | `count` and `branches`: `branch_id`, `branch_name` |
| `get_stock_by_product` | `sku` (required, not case-sensitive) | `sku`, `total_quantity`, and `branches`: `branch_name`, `quantity` (0 = sold out) |
| `get_stock_by_branch` | `branch_name` (required, not case-sensitive), `include_out_of_stock` (default false) | `branch_name`, `count`, and `products`: `sku`, `quantity` |
| `find_branches_for_order` | `items`: list of `{"sku": "...", "quantity": n}` (quantity 1 or more) | See below |

**`find_branches_for_order` result**

- `branches_with_everything`: branches that can supply the whole order on their own
- `suggested_branches`: if none can, the branches to visit and how many of each
  product to collect at each, e.g. `Melbourne CBD: 5 × HB-LAP-1001, Geelong: 1 × HB-LAP-1001`.
  A product is split across branches only when no single branch has enough.
- `items_not_available`: products that all branches together don't have enough of,
  as `{sku, wanted, total_available}`
- `details`: wanted vs available for every branch and item

The plan is calculated in Python so the agent doesn't have to do the arithmetic.
It keeps visits low (whole items first, then splits that reuse branches already
being visited) but isn't guaranteed to be the absolute minimum in every case.

## Error handling

| Error code | When | Tools |
| --- | --- | --- |
| `invalid_identifier` | `product_id_or_sku` is not a number or a SKU pattern | `get_product` |
| `not_found` | The Product API returns 404, or no branch has that name | `get_product`, `get_stock_by_branch` |
| `unavailable` | The Product API or the database can't be reached | all |
| `timeout` | The Product API takes longer than 10 seconds | product tools |
| `api_error` | The Product API returns any other failure status (for example 503) | product tools |
| `invalid_response` | The Product API's reply isn't readable JSON | product tools |
| `invalid_order` | `find_branches_for_order` is given no items | `find_branches_for_order` |

A quantity of 0 or less, or a missing field, is rejected by input validation
(Pydantic) before the tool runs.

The server's instructions tell the agent to use only tool data and to say the
information is unavailable whenever a tool returns an error.

### Security

- **Read-only database user** (`MCP_DB_USER`): may only `SELECT` from `branches`
  and `branch_stock`. It can't see `users` or change any data, even if the
  server had a bug.
- **Parameterised SQL**: values are passed separately from the SQL text, which
  prevents SQL injection.
- **Identifier allow-list**: `get_product` only accepts a number or a SKU
  (`[0-9]+|[A-Za-z0-9]+(-[A-Za-z0-9]+)+`), so text such as `search?q=...` or
  `../health` never reaches the Product API.
- **Only needed API behaviour is exposed**: no tool offers the API's testing
  switches, suppliers or categories endpoints, and `list_products` returns
  summary fields only.
- **Local-only port**: published as `127.0.0.1:8001`, so other devices on the
  network can't reach it.

## Configuration

Set in the root `.env` (copy from `.env.example`) and passed in by `docker-compose.yml`.

| Variable | Default in code | Purpose |
| --- | --- | --- |
| `PRODUCT_API_URL` | `http://localhost:5001` | Product API address (`http://product-api:5000` in Docker) |
| `MCP_PORT` | `8001` | Port the server listens on |
| `DB_HOST` / `DB_PORT` | `localhost` / `5432` | Database address (`db` in Docker) |
| `POSTGRES_DB` | `hbntory` | Database name |
| `MCP_DB_USER` / `MCP_DB_PASSWORD` | `hbntory_readonly` / empty | Read-only database login |

Keep `MCP_DB_PASSWORD` free of single quotes; they break the user-creation script.

## Setup and running

Requires Docker Desktop. On Windows with WSL, turn on **Settings → Resources →
WSL integration** for your distro and restart the terminal.

From the repository root:

```bash
cp .env.example .env              # then set your own passwords
docker compose up -d --build      # starts every service
docker compose ps                 # mcp-server should show "healthy"
```

Load the test stock (development only, safe to run more than once):

```bash
docker compose exec -T db psql -U hbntory_app -d hbntory < product_mcp_server/db/test_stock.sql
```

The read-only user is created only when the database volume is first created.
If your database existed before this script was added, reset it once with
`docker compose down -v` (this deletes local database data), then start again.

After changing `server.py`: `docker compose up -d --build mcp-server`.
Logs: `docker compose logs -f mcp-server`.

## Testing manually

Use MCP Inspector (needs a recent Node.js; in WSL run `nvm use --lts` if you
get a `stripVTControlCharacters` error):

```bash
npx @modelcontextprotocol/inspector
```

Connect with transport **Streamable HTTP** and URL `http://localhost:8001/mcp`,
then open **Tools → List Tools** (six tools). For list inputs, turn on
**Edit as JSON**.

### Test cases and results

Run 12–15 Dec 2026 against the Holberton Product API and `db/test_stock.sql`. With the stock from `seed.py` the quantities differ; the [AI service examples](../ai_service/README.md#supported-questions) use seeded stock.

| Tool | Input | Expected and observed |
| --- | --- | --- |
| `list_products` | none | 39 products (discontinued one hidden) |
| `list_products` | `search: keyboard` | 2 products |
| `list_products` | `include_discontinued: true` | 40 products |
| `get_product` | `HB-LAP-1001` or `1` | Holberton Student Laptop 14 |
| `get_product` | `999` | `not_found` |
| `get_product` | empty, `search`, `search?q=keyboard`, `../health` | `invalid_identifier` |
| `get_product` | Product API container stopped | `unavailable` |
| `list_branches` | none | Ballarat, Geelong, Melbourne CBD |
| `get_stock_by_product` | `hb-lap-1001` | Melbourne CBD 5, Geelong 2, Ballarat 0, total 7 |
| `get_stock_by_branch` | `geelong` | 5 products |
| `get_stock_by_branch` | `Sydney` | `not_found` |
| `find_branches_for_order` | 3 × HB-LAP-1001, 2 × HB-KBD-4101, 4 × HB-MSE-4201 | Melbourne CBD has everything |
| `find_branches_for_order` | 2 × HB-CAM-5101, 1 × HB-SSD-7101, 1 × HB-LAP-1001 | Geelong (2 webcams, 1 laptop), Ballarat (1 SSD) |
| `find_branches_for_order` | 6 × HB-LAP-1001 | Melbourne CBD 5, Geelong 1 |
| `find_branches_for_order` | 50 × HB-LAP-1001 | Not available: wanted 50, total 7 |
| `find_branches_for_order` | quantity 0 | Rejected by validation |
| Any stock tool | Database stopped | `unavailable` |
| Read-only user | `SELECT * FROM users` | `permission denied` |

Example input for `find_branches_for_order`:

```json
{"items": [{"sku": "HB-LAP-1001", "quantity": 6}]}
```

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Stock tools return empty results | Load `db/test_stock.sql` (see above) |
| Stock tools return `unavailable` | `docker compose ps`: is `db` healthy? Check `docker compose logs mcp-server` |
| `role "hbntory_readonly" does not exist` | Database predates the script: `docker compose down -v`, then start again |
| Product tools return `unavailable` | Is `product-api` running? Open http://localhost:5001/health |
| `docker: command not found` in WSL | Turn on WSL integration in Docker Desktop and restart the terminal |
| Inspector stays Disconnected | Check `mcp-server` is healthy and the URL ends in `/mcp` |
