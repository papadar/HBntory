"""Entry point: gunicorn wsgi:app (or: flask --app wsgi run --port 8002 --debug)."""
from app import create_app

app = create_app()
