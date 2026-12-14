"""Pages for signed-in users, plus a health check."""
from flask import Blueprint, jsonify, render_template
from flask_login import login_required
from sqlalchemy import text

from . import db_session

bp = Blueprint("main", __name__)


@bp.route("/")
@login_required
def index():
    return render_template("dashboard.html")


@bp.route("/health")
def health():
    try:
        db_session.execute(text("SELECT 1"))
    except Exception:
        return jsonify(status="unavailable"), 503
    return jsonify(status="ok")
