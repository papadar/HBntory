# HBntory Backoffice

## Database

| File | Purpose |
| --- | --- |
| `db/schema.sql` | Tables, indexes and trigger |
| `db/seed.py` | Development data: `admin` user, 2 branches, stock for every Product API product |
| `db/migrations/` | Changes for databases created from an older `schema.sql` |
| `db/queries.sql` | Reference stock queries (not run automatically) |

### Setup

Run from the repository root.

1. Copy `.env.example` to `.env` and set the passwords.
2. Start the database and Product API: `docker compose up -d db product-api`
3. Create a venv: `python3 -m venv .venv` 
4. Activate venv: `source .venv/bin/activate`
5. Install dependencies: `pip install -r backoffice/requirements.txt`
6. Load the sample data: `python backoffice/db/seed.py`

`schema.sql` runs automatically only when the database volume is empty.
After changing it, or if you started the database before it existed, reset
with `docker compose down -v` (**this deletes all local data**).

### Updating an existing database

To keep your data instead, apply the files in `db/migrations/` in order. Each is safe to
run more than once. From the repository root:

```bash
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < backoffice/db/migrations/001_lowercase_usernames_and_login_failures.sql
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < backoffice/db/migrations/002_admin_without_branch.sql
```

`001` converts existing usernames to lowercase (the seeded `Admin` becomes `admin`) and
adds the `login_failures` table. It stops without changing anything if two usernames
differ only by case.

`002` makes `users.branch_id` optional, clears the admin's branch, and adds a trigger so the
admin can never have a branch and a manager or staff user can never be without one.

## Web app (login)

Flask + SQLAlchemy app in `app/`. Users sign in with the username and password
stored in the `users` table (Argon2id hashes, as created by `db/seed.py`).

Usernames are stored in lowercase: capitals typed when creating, renaming or signing in
are converted, and the database enforces it with a trigger and a CHECK constraint.

Failed sign-ins are rate limited, counted in the `login_failures` table so the limit holds
across gunicorn workers. Within 15 minutes, one IP address gets 5 failures per username
and 20 in total; after that it gets HTTP 429 with `Retry-After` until the oldest counted
failure is 15 minutes old. A successful sign-in clears that IP's failures for that
username. The limits can be changed with the `LOGIN_FAILURE_WINDOW`,
`LOGIN_MAX_FAILURES_PER_USER` and `LOGIN_MAX_FAILURES_PER_IP` app config keys.

| File | Purpose |
| --- | --- |
| `app/__init__.py` | App factory, database connection, CSRF, security headers |
| `app/models.py` | SQLAlchemy models for `users`, `user_types`, `branches` |
| `app/auth.py` | `/login` and `/logout` |
| `app/ratelimit.py` | Limits failed sign-ins per IP and username |
| `app/routes.py` | `/` (the button page for each role) and `/health` |
| `app/users.py` | Admin-only user management (`/users/...`) |
| `app/stock.py` | Common-user stock changes (`/stock/...`) |
| `app/products.py` | Product API: SKU checks and the product catalogue |
| `app/permissions.py` | `admin_required` and `common_user_required` |
| `app/static/app.js` | Builds the page for the pressed button |
| `wsgi.py` | gunicorn entry point |

### Run with Docker

1. Add `BACKOFFICE_SECRET_KEY` to `.env` (see `.env.example` for how to generate one).
2. Start the database and load the sample data (see Setup above).
3. `docker compose up -d --build backoffice`
4. Open http://localhost:8002 and sign in as `admin` with `ADMIN_PASSWORD` from `.env`.

### Run locally

```bash
pip install -r backoffice/requirements.txt
cd backoffice && flask --app wsgi run --port 8002 --debug
```

### Tests

```bash
cd backoffice && python -m unittest discover -s tests -v
```

Tests use in-memory SQLite, so no database is needed.

## What each role can do

The page shows a row of buttons. Pressing one keeps it pressed in and builds the
matching fields and confirm button below it.

**Admin** (cannot touch stock): List users, Create user, Modify user (username and
type), Change password, Change branch, Delete user. Delete is a soft delete: the row
stays with `deleted_at` set, the user can't sign in, and the username stays reserved.
Admin accounts are listed but can't be modified, moved or deleted from the page. As in the
spec, the admin has no branch (shown as `-` in the list).

**Common users** (manager, staff): View stock (SKU, item name, quantity, last updated), Add stock, Remove stock.
Item names are read from the Product API when the page loads and are never stored; if a name can't be
found the table shows `-`. Always on their
own branch, which comes from their account and never from the request. Added SKUs must
exist in the Product API (`PRODUCT_API_URL`). Removing more than is held is refused.
The check runs inside a single `UPDATE`, so it holds even with simultaneous requests.
Limits: 100,000 per operation, 1,000,000 per SKU per branch.

Passwords need at least 10 characters. Changing a password, deleting a user or moving
them to another branch takes effect on their next request.

### Upgrading an existing database

`schema.sql` gained a `users.deleted_at` column. Either wipe and rebuild
(`docker compose down -v`, then `docker compose up -d --build db`, then seed), or keep
your data:

```bash
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "ALTER TABLE users ADD COLUMN deleted_at TIMESTAMPTZ;"'
```

## Look and feel

The backoffice pages use the same header, footer, typography, panel and buttons as the
public home page (`client_web`).

- `app/static/style.css` is an **exact copy** of `client_web/style.css`. Don't edit it
  here. When the home page styles change, re-copy it from the repo root:
  `cp client_web/style.css backoffice/app/static/style.css`
  (a test fails if the two files differ).
- `app/static/backoffice.css` holds everything the backoffice adds on top.
- The **Home** link and the logo go to the public site. The address comes from
  `CLIENT_WEB_URL` (default `http://localhost:8080`, or `WEB_PORT` when Compose sets it).
- The home page's **Login** link points at `http://localhost:8002/login`. If you change
  `BACKOFFICE_PORT`, update that link in `client_web/index.html` too.

### Times

Times are stored and sent in UTC. The page shows them in the viewer's own time zone (the
browser converts them); hover a time to see the zone used and the UTC value. If JavaScript
can't run, the UTC time is shown and labelled `UTC`.
