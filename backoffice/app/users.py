"""User management. Admins only."""
import re

from flask import Blueprint, flash, redirect, request, url_for
from flask_login import current_user, login_user
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from . import db_session
from .auth import hasher
from .models import ADMIN_TYPE, Branch, User, UserType
from .permissions import admin_required

bp = Blueprint("users", __name__, url_prefix="/users")

USERNAME_RE = re.compile(r"[A-Za-z0-9._-]{3,50}")
MIN_PASSWORD = 10
MAX_PASSWORD = 1024


def _back(view):
    return redirect(url_for("main.index", _anchor=view))


def _fail(view, message):
    flash(message, "error")
    return _back(view)


def _ok(view, message):
    flash(message, "success")
    return _back(view)


def _int(name):
    try:
        return int(request.form.get(name, ""))
    except ValueError:
        return None


def _password_error(password, confirm):
    if password != confirm:
        return "The passwords do not match."
    if len(password) < MIN_PASSWORD:
        return f"The password must be at least {MIN_PASSWORD} characters."
    if len(password) > MAX_PASSWORD:
        return f"The password must be at most {MAX_PASSWORD} characters."
    return None


def _username_taken(username, except_user_id=None):
    # Soft-deleted users keep their names reserved. lower() on both sides still matters for
    # any row written before usernames were forced to lowercase.
    query = select(User.user_id).where(func.lower(User.username) == username.lower())
    if except_user_id is not None:
        query = query.where(User.user_id != except_user_id)
    return db_session.scalar(query) is not None


def _common_type(type_id):
    if type_id is None:
        return None
    return db_session.scalar(
        select(UserType).where(UserType.user_type_id == type_id, UserType.type_name != ADMIN_TYPE)
    )


def _common_user(user_id):
    """An active, non-admin user. Admin accounts can't be edited or deleted here."""
    if user_id is None:
        return None
    return db_session.scalar(
        select(User)
        .join(User.user_type)
        .where(User.user_id == user_id, User.deleted_at.is_(None), UserType.type_name != ADMIN_TYPE)
    )


@bp.post("/create")
@admin_required
def create():
    view = "create-user"
    username = request.form.get("username", "").strip().lower()  # stored in lowercase
    password = request.form.get("password", "")
    user_type = _common_type(_int("user_type_id"))
    branch_id = _int("branch_id")

    if not USERNAME_RE.fullmatch(username):
        return _fail(view, "Usernames are 3 to 50 characters: letters, digits, dots, dashes and underscores.")
    error = _password_error(password, request.form.get("confirm", ""))
    if error:
        return _fail(view, error)
    if user_type is None:
        return _fail(view, "Choose a user type.")
    if branch_id is None or db_session.get(Branch, branch_id) is None:
        return _fail(view, "Choose a branch.")
    if _username_taken(username):
        return _fail(view, "That username is already taken.")

    db_session.add(User(
        username=username,
        password_hash=hasher.hash(password),
        user_type_id=user_type.user_type_id,
        branch_id=branch_id,
    ))
    try:
        db_session.commit()
    except IntegrityError:
        db_session.rollback()
        return _fail(view, "That username is already taken.")
    return _ok(view, f"Created user {username}.")


@bp.post("/modify")
@admin_required
def modify():
    view = "modify-user"
    user = _common_user(_int("user_id"))
    user_type = _common_type(_int("user_type_id"))
    username = request.form.get("username", "").strip().lower()  # stored in lowercase

    if user is None:
        return _fail(view, "Choose a user.")
    if not USERNAME_RE.fullmatch(username):
        return _fail(view, "Usernames are 3 to 50 characters: letters, digits, dots, dashes and underscores.")
    if user_type is None:
        return _fail(view, "Choose a user type.")
    if _username_taken(username, except_user_id=user.user_id):
        return _fail(view, "That username is already taken.")

    user.username = username
    user.user_type_id = user_type.user_type_id
    try:
        db_session.commit()
    except IntegrityError:
        db_session.rollback()
        return _fail(view, "That username is already taken.")
    return _ok(view, f"Updated user {username}.")


@bp.post("/password")
@admin_required
def password():
    view = "change-password"
    user_id = _int("user_id")
    # Any active user, so an admin can also change their own password.
    user = None if user_id is None else db_session.scalar(
        select(User).where(User.user_id == user_id, User.deleted_at.is_(None))
    )
    if user is None:
        return _fail(view, "Choose a user.")
    error = _password_error(request.form.get("password", ""), request.form.get("confirm", ""))
    if error:
        return _fail(view, error)

    user.password_hash = hasher.hash(request.form["password"])
    db_session.commit()
    if user.user_id == current_user.user_id:
        login_user(user)  # the old session token is now invalid; keep this session going
    return _ok(view, f"Changed the password for {user.username}. Their open sessions were signed out.")


@bp.post("/branch")
@admin_required
def branch():
    view = "change-branch"
    user = _common_user(_int("user_id"))
    branch_id = _int("branch_id")
    new_branch = None if branch_id is None else db_session.get(Branch, branch_id)

    if user is None:
        return _fail(view, "Choose a user.")
    if new_branch is None:
        return _fail(view, "Choose a branch.")

    user.branch_id = new_branch.branch_id
    db_session.commit()
    return _ok(view, f"Moved {user.username} to {new_branch.branch_name}.")


@bp.post("/delete")
@admin_required
def delete():
    view = "delete-user"
    user = _common_user(_int("user_id"))
    if user is None:
        return _fail(view, "Choose a user.")

    user.deleted_at = func.now()  # soft delete: the row stays, the user can no longer sign in
    db_session.commit()
    return _ok(view, f"Deleted user {user.username}.")
