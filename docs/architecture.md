# HBntory: Architecture Document

Aladar Apponyi Lucas Fisher Tyren Howarth

HBntory is an inventory system for a retail company with several branches. It has an authenticated Backoffice for staff and a public chat page where anyone can ask about products and stock in plain language. It is built from six services that run as separate Docker containers, started together with docker compose. This version (16 Dec 2026) describes the system as built on main.

## System at a glance

![The AI reaches all data through the MCP server: HBntory services and connections, colour = owner](images/architecture.png)

Staff use the Backoffice on the top left; the public uses the chat page at the bottom. The only path from the AI to product or stock data runs through the MCP server.

## Services and responsibilities

The system has six components. Our team builds four of them and configures PostgreSQL. The Product API is provided.

| Service | Owner | Built with | Responsibility |
| --- | --- | --- | --- |
| Backoffice Service | Aladar | Flask with Jinja2 server-rendered pages, SQLAlchemy, Flask-Login, gunicorn. Port 8002 | Authenticated internal web app. Login with Argon2id-hashed passwords and CSRF-protected forms. Admin manages users; common users manage stock for their own branch. The only service that writes to the database. |
| Relational Database | Aladar | PostgreSQL 16, built from db.Dockerfile | Stores users, user types, branches and stock quantities by SKU. No product details. Creates its tables and the MCP read-only user on first start. |
| External Product API | Holberton (run by Lucas) | Provided Python app (standard-library HTTP server, no extra libraries), built from the Holberton repo. Port 5001 | Read-only source of all product data: 40 products from 5 suppliers. |
| Product MCP Server | Lucas | MCP Python SDK 2.x, httpx, psycopg, pydantic. Port 8001 | Bridge between the AI and the data: two product tools (Product API) and four read-only stock tools (database). |
| AI Query Service | Tyren | Google ADK with LiteLLM, run as the ADK API server. Port 8000 (internal) | Runs the inventory\_assistant agent with the six MCP tools and the local Ollama model, and turns tool results into answers and choice buttons for the chat page. |
| Client Web Interface | Tyren | Static HTML/CSS/JS served by nginx. Port 8080 | Public chat page with no login. nginx also forwards chat requests to the AI Query Service. |

The model itself runs outside Docker: Ollama on each developer's computer (qwen3.5:4b), so it can use that machine's GPU.

## How services communicate

Browsers talk to the system over HTTP. Inside Docker, services reach each other by service name on a private network. The AI-to-MCP link uses the MCP protocol, and database access uses SQL.

| From | To | Method | Purpose |
| --- | --- | --- | --- |
| Internal user's browser | Backoffice Service | Server-rendered HTML pages and form posts, session cookie (Flask-Login) | Log in, manage users or stock |
| Backoffice Service | Database | SQLAlchemy, read-write user | Users, branches, stock |
| Backoffice Service | Product API | REST GET | Product names and details beside stock |
| Anonymous user's browser | Client Web Interface | HTTP | Load the chat page |
| Client Web Interface (browser) | AI Query Service | HTTP through nginx at /ai/: create a chat session, then send each question to the ADK API with a streamed reply (server-sent events) | Ask a question, receive the answer |
| AI Query Service | Ollama (on the host) | HTTP, host.docker.internal:11434 | Model reasoning and tool selection |
| AI Query Service | Product MCP Server | MCP over streamable HTTP, mcp-server:8001/mcp | Call product and stock tools |
| Product MCP Server | Product API | REST GET, product-api:5000 | List products, get product details |
| Product MCP Server | Database | SQL, read-only user | Branch and stock lookups |

Every port published to the computer is bound to 127.0.0.1, so only the developer's own machine can reach the services. Other devices on the same network cannot.

**Change from the original plan:** decision 5 chose a stateless POST /ask request. As built, the chat uses the ADK API server's sessions and streams each reply. The spec allows this: it doesn't require conversation history, but doesn't forbid it either.

## Data stored locally

The PostgreSQL database holds four tables, defined in backoffice/db/schema.sql. It stores only a product's SKU, never its name, description, price, image or other metadata.

| Table | Columns | Rules |
| --- | --- | --- |
| branches | branch\_id, branch\_name | Names are unique. Seeded by seed.py. |
| user\_types | user\_type\_id, type\_name | admin, manager, staff |
| users | user\_id, username, password\_hash, user\_type\_id, branch\_id, deleted\_at | Usernames are unique. Passwords hashed with Argon2id. Common users (manager, staff) have a branch; the admin has none (branch\_id is NULL), enforced by a trigger. deleted\_at marks a soft-deleted user who can no longer sign in; usernames are not reused. |
| branch\_stock | branch\_id, sku, quantity, updated\_at | One row per branch and SKU (primary key). Quantity can never be negative: a CHECK constraint in the database, plus validation in the Backoffice. updated\_at is set automatically by a trigger. |

**Open against the spec:** the spec has one admin and common users only, and only common users belong to a branch. The schema has three user types, but the code treats manager and staff alike as common users (decision 16), so it behaves like the spec. As in the spec, only common users belong to a branch (decision 19).

The Backoffice connects with the read-write user (POSTGRES\_USER). The MCP server connects with a read-only user (MCP\_DB\_USER), created by product\_mcp\_server/db/02-mcp-readonly-user.sh, which may only SELECT from branches and branch\_stock. It can't see users or change any data.

## Data from the Product API

Every piece of product information comes from the external Product API at the moment it is needed: names, descriptions, prices, suppliers and any other metadata. The API is read-only and runs from the [Holberton repo](https://github.com/hbtn-edu/hbntory-products-api).

Two services call it. The Backoffice uses it to show product names next to stock quantities. The MCP server uses it when the AI agent calls a product tool. Product data is never copied into our database, so there is a single source of truth.

| Endpoint | Used by | Returns |
| --- | --- | --- |
| GET /api/v1/products | MCP list\_products | A page of products (up to 100); discontinued ones hidden unless asked |
| GET /api/v1/products/search?q=... | MCP list\_products (with search text) | Products matching name, SKU, description or tags |
| GET /api/v1/products/{id or SKU} | MCP get\_product, Backoffice | One product, by numeric id (1) or SKU (HB-LAP-1001), or 404 |
| GET /health | docker-compose healthcheck | Status and product count |

Products are identified in our database by SKU.

## How the AI agent accesses product and stock data

The agent reaches data only through our Product MCP Server. It never calls the Product API or the database directly, and it never writes SQL.

| Tool | Source | Returns |
| --- | --- | --- |
| list\_products(search, include\_discontinued) | Product API | Product summaries: id, sku, name, category, brand, price |
| get\_product(product\_id\_or\_sku) | Product API | One product's full details; only a number or SKU is accepted |
| list\_branches() | Database | Branch ids and names |
| get\_stock\_by\_product(sku) | Database | Each branch's quantity of that product, and the total |
| get\_stock\_by\_branch(branch\_name, include\_out\_of\_stock) | Database | The SKUs and quantities a branch holds |
| find\_branches\_for\_order(items) | Database | A branch with the whole order, or a visit plan with quantities per branch (splitting a product when needed), and any shortages |

Every tool returns a clear error (for example not\_found, unavailable, invalid\_identifier) instead of failing silently. Full definitions and test results are in product\_mcp\_server/README.md.

The agent's instructions tell it to answer only from current tool results, never invent products, prices, SKUs or quantities, ask which model is meant when a name matches several, and decline questions unrelated to HBntory inventory. Calculations such as splitting an order across branches are done in the MCP server's code, not by the model. The AI service then shows results on the chat page, including choice buttons when it needs the user to pick a product.

**Example: "I want to buy 6 student laptops. Which branches should I go to?"**

1. The chat page sends the question through nginx to the AI Query Service.
2. The agent calls list\_products with "laptop" to find the matching SKU, HB-LAP-1001. If several models matched, it would ask the user to choose first.
3. It calls find\_branches\_for\_order with 6 × HB-LAP-1001.
4. The MCP server reads branch\_stock as the read-only user. No branch has 6, so it plans a split: Melbourne CBD 5, Geelong 1.
5. The agent reads the plan back, and the page shows the answer.

## Design principles

- **One writer:** only the Backoffice writes to the database. Every other service reads.
- **One source of product truth:** product details always come from the Product API.
- **Backend-enforced security:** login and role checks run on the server for every request. Hiding buttons in the UI is only a convenience.
- **Least privilege for the AI:** the agent sees data only through six read-only tools, and the MCP server's database user can read only branches and stock.
- **Calculations in code, not the model:** order planning and totals are worked out in Python, so a small local model only has to report them.
- **Validate input at the boundary:** product identifiers are checked against an allow-list, SQL uses parameters, and order quantities must be 1 or more.
- **Local-only exposure:** every published port is bound to 127.0.0.1.
- **Independent services:** each component runs in its own container and can be developed and tested on its own.

## Minimum viable product

The MVP covers every mandatory requirement:

**Build first:**

| # | Item | Status |
| --- | --- | --- |
| 1 | docker-compose with the Product API and PostgreSQL; schema and seed data | Done |
| 2 | Backoffice login and role enforcement | Done |
| 3 | Admin user management: list, create, modify, change password, change branch, soft delete | Done |
| 4 | Common user stock operations: add, remove, consult, list products in stock | Done |
| 5 | MCP server product tools, then read-only stock tools | Done |
| 6 | AI Query Service answering only from tool results | Done |
| 7 | Client web page connected to the AI Query Service | Done |
| 8 | End-to-end tests: questions from the chat page through the AI and MCP server to the API and database | In progress |

**Leave for later:**

- Styling and visual polish
- Pagination, nicer error pages
- Wider test coverage

**Optional, only if time allows:**

- Streamed answers over WebSockets
- Caching Product API responses
- An audit log of stock movements
- Several specialised AI agents instead of one
- API documentation (Swagger)
