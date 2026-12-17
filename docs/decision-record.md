# HBntory: Decision Record

Lucas, Aladar, Tyren · updated 16 Dec 2026

## Summary

The team has agreed eighteen decisions for HBntory so far. Each one is set out below with the option chosen, its main benefit and its main trade-off.

| # | Area | Decision |
| --- | --- | --- |
| 1 | Team ownership | Aladar: Backoffice + database · Lucas: Product API + MCP server · Tyren: AI Query Service + client |
| 2 | Product data | Comes only from the external Product API, never stored locally |
| 3 | Database | PostgreSQL, accessed by the Backoffice via SQLAlchemy |
| 4 | Backoffice UI | Server-side rendering: Flask + Jinja2 pages and HTML form posts (revised) |
| 5 | Client ↔ AI Query Service | HTTP to the ADK API server through nginx: chat sessions, streamed replies (revised) |
| 6 | AI Query Service ↔ MCP server | MCP streamable HTTP, separate containers |
| 7 | AI access to stock | Our own Product MCP server, extended with read-only stock tools |
| 8 | Password hashing | Argon2id via argon2-cffi |
| 9 | AI agent framework | Google Agent Development Kit (ADK) with LiteLLM |
| 10 | LLM | Ollama running locally on each host, model qwen3.5:4b |
| 11 | Number of agents | One agent for the MVP |
| 12 | Containers | Every service has its own Dockerfile and runs in docker-compose |
| 13 | Network exposure | Published ports bound to 127.0.0.1 (this computer only) |
| 14 | Product identifier in stock | SKU (for example HB-LAP-1001) |
| 15 | Soft delete | deleted\_at timestamp; deleted users can't sign in; usernames are not reused |
| 16 | User roles | Admin, or common user (manager and staff are both treated as common) |
| 17 | Branches | Seeded only, not managed in the Backoffice |
| 18 | Stock rows at 0 | Kept, never deleted; quantity can't go below 0 |
| 19 | Admin's branch | Admin has none (NULL); common users must have one, enforced by a trigger |

## 1. Team ownership

**Option selected:** Each person owns a connected chain of services.

- **Aladar:** Backoffice Service, Relational Database, repo skeleton
- **Lucas:** External Product API setup, Product MCP Server, docker-compose
- **Tyren:** AI Query Service, Client Web Interface

**Main benefit:** Each owner controls a full path through the system, so there are fewer hand-offs. The three contracts between areas are clear: the DB schema (Aladar → Lucas), the MCP tool definitions (Lucas → Tyren) and the /ask format (Tyren).

**Trade-off:** The workload feels uneven. The Backoffice has the most features, so Lucas takes the shared setup work to balance it. Each area depends on the others' contracts being agreed early.

## 2. Product data source

**Option selected:** All product information (names, descriptions, prices, images, metadata) comes from the external Product API at request time. Our database stores only the product\_id needed to link stock to a product.

**Main benefit:** One source of truth for product data, as the spec requires. There is no risk of local copies going out of date.

**Trade-off:** Any screen or answer that shows product details depends on the Product API being available. Each one also costs an extra network call.

## 3. Database

**Option selected:** PostgreSQL. The Backoffice accesses it through SQLAlchemy. It stores three tables: users, branches and stock.

**Main benefit:** It handles several services connecting at once: the Backoffice writes and the MCP server reads. It supports CHECK constraints (such as quantity >= 0) and separate database users. That lets us give the MCP server a read-only user limited to branches and stock.

**Trade-off:** One more container to run and configure, compared with a file-based database like SQLite.

**Alternatives considered:** SQLite is simpler, but awkward to share between containers, and it has no user permissions. MySQL would work, but offers no advantage here.

## 4. Backoffice UI

**Option selected (revised ):** server-side rendering. Flask builds each page on the server from Jinja2 templates (login and dashboard). Actions such as creating a user or adding stock are ordinary HTML form posts (for example POST /users/create, POST /stock/add). After each one the server redirects back to the dashboard and shows a success or error message. A small JavaScript file only switches which form is shown and fills in fields; it calls no API. Authentication uses session cookies via Flask-Login, forms are CSRF-protected, and every route checks login and role on the server: a failed login returns 401 and a route the user's role can't use returns 403. The Backoffice reads product names from the Product API.

**Main benefit:** less code and fewer moving parts. There is one Flask app with no separate API layer, and no JavaScript error handling. Role checks and validation all live in the server routes. Redirecting after each form post stops a refresh from submitting the same action twice.

**Trade-off:** each action reloads the page, so it's less interactive than a JavaScript frontend. The UI and backend are tied together in one app. Backend authorization is tested with the Flask test client in the unit tests, rather than by calling JSON endpoints with curl.

**Original decision:** a REST API with JSON endpoints under /api/, plus an HTML/CSS/JS frontend calling it from the same Flask app. Its benefits were a clean split between data and presentation, and a style matching the REST used elsewhere. Its cost was building both the API and the JavaScript that calls it.

**Why it changed:** to be confirmed by Aladar. Server-side rendering was the simpler option considered at the start, and fits an internal tool with a few forms and tables. The spec says visual polish is not the priority.

## 5. Client Web Interface ↔ AI Query Service

**Option selected (revised):** the chat page talks to the AI Query Service over HTTP, through nginx at /ai/. The AI Query Service runs as Google ADK's API server. The page creates a chat session, then sends each question to the session and receives the reply as a stream of server-sent events.

**Main benefit:** it uses ADK's built-in server instead of a custom endpoint, so there is less code to write. Streaming shows progress while the local model works, and sessions let the agent ask a follow-up (for example, which laptop model the user means) and keep the answer in context. nginx serves the page and the AI from the same address, so no cross-origin setup is needed.

**Trade-off:** more moving parts than a single request: sessions are stored (in the agent\_sessions volume), and the page has to handle a stream. The spec says each question may be treated independently and history isn't required. Keeping it is allowed, but the agent must still answer from current tool results, not from earlier answers.

**Original decision:** a stateless REST request, POST /ask, with the whole answer returned at once. It was simpler, but would have meant writing our own endpoint and couldn't support follow-up questions such as choosing between product models. WebSockets were also considered and not needed: streamed HTTP gives the same live feel with less setup.

**Why it changed:** Tyren built the AI Query Service on ADK, whose API server already provides sessions and streaming. Using it directly was less work than wrapping it in a custom POST /ask endpoint, and it supports the clarification step the agent uses.

## 6. AI Query Service ↔ MCP server

**Option selected:** MCP's streamable HTTP transport. The MCP server and the AI Query Service run in separate containers, and the AI service connects to the MCP server's address on the internal Docker network. The MCP server is not exposed publicly.

**Main benefit:** The MCP server is a truly independent service that can be developed, tested (for example with MCP Inspector) and restarted on its own. This matches our architecture and the team split.

**Trade-off:** Slightly more configuration than stdio (ports, service names, startup order) and a small network overhead.

**Alternative considered:** With stdio, the AI service would launch the MCP server as a child process. That is simpler locally, but it ties the two services together.

## 7. AI access to stock information

**Option selected:** We extend our own Product MCP server with read-only stock tools instead of using a third-party database MCP tool. The server connects to PostgreSQL with a read-only user that can only SELECT from branches and stock.

| Tool | Source | Purpose |
| --- | --- | --- |
| list\_products | Product API | List all products |
| get\_product(product\_id) | Product API | Details of one product |
| list\_branches | Database | Branch names and IDs |
| get\_stock\_by\_product(product\_id) | Database | Which branches hold a product, and how many |
| get\_stock\_by\_branch(branch\_id) | Database | What a branch has in stock |
| find\_branches\_for\_order(items) | Database | Which branches can fill a multi-product order |

**Main benefit:** Control and safety. The agent can only call a small set of purpose-built queries. It never writes SQL, can't read sensitive tables such as users, and can't change data. Purpose-built tools also make answers more reliable: find\_branches\_for\_order works out the multi-product question in code instead of leaving it to the LLM.

**Trade-off:** More code for us to write and maintain. Each new kind of question may need a new tool.

**Alternative considered:** MCP Toolbox for Databases is quicker to set up and more flexible. But it is another service to configure, and it would need careful restriction to stop the agent querying the users table or running unexpected queries.

## 8. Password hashing

**Option selected:** Argon2id via the argon2-cffi library. Passwords are hashed when the admin creates a user or changes a password, including the seeded admin account, and verified at login. No plain-text password is stored anywhere.

**Main benefit:** Argon2id is OWASP's first-choice algorithm for password storage. It is one-way and salted automatically, so the same password gives a different hash for each user. It is deliberately slow and memory-hard, which makes brute-force attacks with GPUs very expensive.

**Trade-off:** Each login takes slightly longer, by design. It is also less familiar to some developers than bcrypt.

**Alternative considered:** bcrypt is still safe and widely used, but it is not memory-hard. Fast hashes such as MD5 and SHA-256 are unsuitable because they can be guessed billions of times per second.

## 9. AI agent framework

**Option selected:** Google Agent Development Kit (ADK), with LiteLLM connecting it to the model. ADK's built-in MCP toolset connects the agent to our Product MCP server.

**Main benefit:** ADK handles the agent loop, tool calling and sessions, and connects to MCP servers out of the box, so we don't write that plumbing ourselves. LiteLLM lets us change model provider with a one-line setting.

**Trade-off:** More dependencies and more to learn than a plain tool-calling loop, and the framework's behaviour is less visible when debugging.

## 10. LLM provider

**Option selected:** Ollama installed directly on each team member's computer (not in Docker), running the qwen3.5:4b model with a 16,384-token context. The AI container reaches it at host.docker.internal:11434.

**Main benefit:** Free to run, no API keys to manage or leak, and question data never leaves the machine. Running Ollama outside Docker lets it use the computer's GPU directly.

**Trade-off:** Each person must install Ollama, download the model and check GPU use on their own machine. A small local model is less capable than a large hosted one, and speed depends on each person's hardware. The Mac setup is documented but untested.

## 11. Number of AI agents

**Option selected:** One agent (inventory\_assistant) for the MVP.

**Main benefit:** Simplest to build, test and explain. All tools are available to one agent, with one set of instructions.

**Trade-off:** If questions become complex, specialised agents could split the work. That stays an optional extra.

## 12. Containers for every service

**Option selected:** Each of our services (Product MCP Server, AI Query Service, Client Web Interface, and the Backoffice when added) has its own Dockerfile, and all services run together through docker-compose with healthchecks. The Product API is required to run in Docker by the spec; we extended that to everything.

**Main benefit:** The whole system starts with one command, everyone has identical versions and settings, services find each other by name, and the separation matches our architecture.

**Trade-off:** A learning curve, first-time image downloads, and logs read through docker compose logs. Team members can still run their own service directly with Python while developing.

## 13. Network exposure (security)

**Option selected:** Every port published to the host is bound to 127.0.0.1, for example 127.0.0.1:5432:5432. Services can only be reached from the developer's own computer, not from other devices on the same network. Containers still reach each other on Docker's private network by service name.

**Main benefit:** The database, Product API, MCP server and website are not open to anyone else on the same Wi-Fi, such as at school or in a café. This matters most for the database and the MCP server, which have direct data access.

**Trade-off:** Testing from another device (for example a phone) needs the binding changed on purpose. There is no effect on normal development.

## 14. Product identifier in the stock table

**Option selected:** The SKU (for example HB-LAP-1001), stored in the sku column of branch\_stock.

**Main benefit:** Readable and stable, and the Product API accepts it directly, so the agent and the MCP stock tools can look up a product from a stock row without translating IDs.

**Trade-off:** A text key is slightly larger than a number. If the Product API ever changed a product's SKU, stock rows would need updating.

## 15. Soft delete

**Option selected:** a deleted\_at timestamp on users. Empty means active. When the admin deletes a user, deleted\_at is set and the row stays. Sign-in only accepts users whose deleted\_at is empty, and deleted users can't be edited. Usernames are unique across all rows, including deleted ones, so a deleted user's username can't be reused.

**Main benefit:** history is kept (who the user was, which branch they belonged to), a mistaken delete can be undone in the database, and the timestamp records when the user was deleted.

**Trade-off:** every query for active users must filter on deleted\_at, and a username stays taken after its user is deleted.

**Alternative considered:** an is\_active true/false flag. It's equally simple, but doesn't record when the user was deleted.

## 16. User roles

**Option selected:** the schema has three user types (admin, manager, staff), but the code checks only one thing: is this user the admin? The admin manages users and is blocked from stock actions (403). Every other user, manager or staff, is a common user who manages their own branch's stock and is blocked from user management (403).

**Main benefit:** it behaves exactly as the spec's two roles (one admin, common users), enforced on the server, while leaving room to give managers extra rights later.

**Trade-off:** the manager and staff types currently do the same thing, which may confuse a reviewer comparing the schema to the spec. **Still open:** whether to simplify to a single common role. (The admin's branch is settled in decision 19.)

## 17. Branches

**Option selected:** branches are created only by the seed script (seed.py). The Backoffice has no screens for adding or editing branches.

**Main benefit:** the spec doesn't require branch management, so this keeps the Backoffice to the mandatory features.

**Trade-off:** adding a branch means changing the seed data or the database directly.

## 18. Stock rows at zero

**Option selected:** removing stock lowers the quantity and keeps the row, even at 0. The update only succeeds if enough stock is held (checked inside the same database update, so two people removing at once can't push it negative), and the database's CHECK constraint is a second guard.

**Main benefit:** a row at 0 shows a branch normally carries the product but is sold out. The MCP stock tools report it that way, and get\_stock\_by\_branch hides zero rows unless asked.

**Trade-off:** branch\_stock keeps rows for products a branch may never restock.

## 19. The admin has no branch

**Option selected:** users.branch\_id is optional. It is NULL for the admin and required for every common user (manager, staff). A trigger on users (check\_user\_branch) enforces both rules on every insert and update, because a CHECK constraint can't read the user's type from user\_types. Migration 002 applies this to existing databases.

**Main benefit:** the data matches the spec: only common users belong to a branch, and the admin can't be accidentally tied to one.

**Trade-off:** the rule lives in a trigger rather than a plain constraint, and it relies on the admin type being named 'admin'. Renaming that row in user\_types would make the trigger treat the admin as a common user.

## Open decisions

These still need a team decision and will be added to this record once agreed.

- [ ] User roles: keep manager and staff as two common roles, or simplify to one to match the spec (see decision 16)
- [ ] Whether database seeding runs automatically (currently seed.py is run by hand)
- [ ] Check-in schedule and date of the first full end-to-end test
