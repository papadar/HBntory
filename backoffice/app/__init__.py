"""HBntory Backoffice: authenticated internal web application."""
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import scoped_session, sessionmaker

db_session = scoped_session(sessionmaker())
login_manager = LoginManager()
csrf = CSRFProtect()


def require_env(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing {name}. Add it to your .env file.")
    return value


def database_url():
    """Build the PostgreSQL URL from the same variables the other services use."""
    return URL.create(
        "postgresql+psycopg",
        username=require_env("POSTGRES_USER"),
        password=require_env("POSTGRES_PASSWORD"),
        host=os.getenv("DB_HOST") or os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("DB_PORT") or os.getenv("POSTGRES_PORT", "5432")),
        database=require_env("POSTGRES_DB"),
    )


def create_app(config=None, engine=None):
    # Local development reads the repo-root .env; in Docker, Compose supplies the values.
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)

    app = Flask(__name__)
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # Set BACKOFFICE_COOKIE_SECURE=true once the app is served over HTTPS.
        SESSION_COOKIE_SECURE=os.getenv("BACKOFFICE_COOKIE_SECURE", "false").lower() == "true",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    )
    if config:
        app.config.update(config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = require_env("BACKOFFICE_SECRET_KEY")

    if engine is None:
        engine = create_engine(database_url(), pool_pre_ping=True)
    db_session.remove()
    db_session.configure(bind=engine)

    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.session_protection = "strong"

    from .models import User

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db_session.get(User, int(user_id))
        except ValueError:
            return None

    from .auth import bp as auth_bp
    from .routes import bp as main_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)

    @app.teardown_appcontext
    def close_session(_exc):
        db_session.remove()

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; form-action 'self'"
        )
        if not response.headers.get("Cache-Control"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
