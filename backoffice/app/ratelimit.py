"""Rate limiting for sign-in attempts.

Failed sign-ins are recorded in the login_failures table, so the limit holds across every
gunicorn worker and survives restarts. Two limits apply within a sliding window:

* per client IP and username: stops password guessing against one account, without letting
  a stranger lock the real user out from elsewhere;
* per client IP: stops one address from trying many usernames.

A limited request is refused before the password is checked, and the refusal itself isn't
recorded, so waiting out the window always works. A successful sign-in clears that IP's
failures for that username.
"""
import math
from datetime import datetime, timedelta, timezone

from flask import current_app, request
from sqlalchemy import delete, select

from . import db_session
from .models import LoginFailure

DEFAULTS = {
    "LOGIN_FAILURE_WINDOW": 15 * 60,        # seconds
    "LOGIN_MAX_FAILURES_PER_USER": 5,       # per client IP + username, within the window
    "LOGIN_MAX_FAILURES_PER_IP": 20,        # per client IP, any usernames, within the window
}


def _setting(name):
    return current_app.config.get(name, DEFAULTS[name])


def _now():
    return datetime.now(timezone.utc)


def client_ip():
    # The backoffice is reached directly (no reverse proxy), so remote_addr is the client.
    # If a proxy is added later, wrap the app in werkzeug's ProxyFix rather than reading
    # X-Forwarded-For here, which any client can set.
    return request.remote_addr or "unknown"


def _as_utc(value):
    # SQLite hands back naive datetimes; they were written as UTC.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def retry_after(username):
    """Seconds until this client may try `username` again, or 0 if it may try now."""
    window = timedelta(seconds=_setting("LOGIN_FAILURE_WINDOW"))
    now = _now()
    since = now - window
    ip = client_ip()
    base = select(LoginFailure.failed_at).where(LoginFailure.client_ip == ip, LoginFailure.failed_at > since)

    waits = []
    for query, limit in (
        (base.where(LoginFailure.username == username), _setting("LOGIN_MAX_FAILURES_PER_USER")),
        (base, _setting("LOGIN_MAX_FAILURES_PER_IP")),
    ):
        # The attempt that has to age out before another is allowed is the limit-th newest one.
        times = db_session.scalars(query.order_by(LoginFailure.failed_at.desc()).limit(limit)).all()
        if len(times) >= limit:
            waits.append((_as_utc(times[-1]) + window - now).total_seconds())
    return max(1, math.ceil(max(waits))) if waits else 0


def record_failure(username):
    now = _now()
    window = timedelta(seconds=_setting("LOGIN_FAILURE_WINDOW"))
    # Drop rows nobody will look at again, so the table stays small.
    db_session.execute(delete(LoginFailure).where(LoginFailure.failed_at <= now - window))
    db_session.add(LoginFailure(client_ip=client_ip(), username=username[:200], failed_at=now))
    db_session.commit()


def clear_failures(username):
    db_session.execute(
        delete(LoginFailure).where(LoginFailure.client_ip == client_ip(), LoginFailure.username == username)
    )
    db_session.commit()
