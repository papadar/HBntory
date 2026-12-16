"""Login and logout."""
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from flask import Blueprint, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import select

from . import db_session
from .models import User

bp = Blueprint("auth", __name__)

hasher = PasswordHasher()  # Argon2id, matching db/seed.py
# Verified when the username doesn't exist, so a failed login takes about as long
# whether or not the account is real.
_DUMMY_HASH = hasher.hash("not-a-real-password")
MAX_PASSWORD_LENGTH = 1024


def _password_matches(user, password):
    try:
        hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return user is not None


def _safe_next(target):
    """Allow only same-site paths, so ?next= can't redirect to another site."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None
    return target


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    next_url = _safe_next(request.values.get("next"))
    error = None
    status = 200

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = None
        if username and password and len(password) <= MAX_PASSWORD_LENGTH:
            user = db_session.scalar(
                select(User).where(User.username == username, User.deleted_at.is_(None))
            )

        if _password_matches(user, password):
            if hasher.check_needs_rehash(user.password_hash):
                user.password_hash = hasher.hash(password)
                db_session.commit()
            session.clear()  # fresh session on login
            login_user(user)
            session.permanent = True
            return redirect(next_url or url_for("main.index"))

        error = "Invalid username or password."
        status = 401

    return render_template("login.html", error=error, next_url=next_url), status


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    session.clear()
    return redirect(url_for("auth.login"))
