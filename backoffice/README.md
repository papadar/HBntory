# HBntory Backoffice

## Database

| File | Purpose |
| --- | --- |
| `db/schema.sql` | Tables, indexes and trigger |
| `db/seed.py` | Development data: Admin user, 2 branches, sample stock |
| `db/queries.sql` | Reference stock queries (not run automatically) |

### Setup

Run from the repository root.

1. Copy `.env.example` to `.env` and set the passwords.
2. Start the database: `docker compose up -d db`
3. Create a venv: `python3 -m venv .venv` 
4. Activate venv: `source .venv/bin/activate`
5. Install dependencies: `pip install -r backoffice/requirements.txt`
6. Load the sample data: `python backoffice/db/seed.py`

`schema.sql` runs automatically only when the database volume is empty.
After changing it, or if you started the database before it existed, reset
with `docker compose down -v` (**this deletes all local data**).

## Web app (login)

Flask + SQLAlchemy app in `app/`. Users sign in with the username and password
stored in the `users` table (Argon2id hashes, as created by `db/seed.py`).

| File | Purpose |
| --- | --- |
| `app/__init__.py` | App factory, database connection, CSRF, security headers |
| `app/models.py` | SQLAlchemy models for `users`, `user_types`, `branches` |
| `app/auth.py` | `/login` and `/logout` |
| `app/routes.py` | `/` (login required) and `/health` |
| `wsgi.py` | gunicorn entry point |

### Run with Docker

1. Add `BACKOFFICE_SECRET_KEY` to `.env` (see `.env.example` for how to generate one).
2. Start the database and load the sample data (see Setup above).
3. `docker compose up -d --build backoffice`
4. Open http://localhost:8002 and sign in as `Admin` with `ADMIN_PASSWORD` from `.env`.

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
