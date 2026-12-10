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
