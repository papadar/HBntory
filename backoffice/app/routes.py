"""The main page, plus a health check."""
from flask import Blueprint, jsonify, render_template
from flask_login import current_user, login_required
from sqlalchemy import select, text
from sqlalchemy.orm import joinedload

from . import db_session
from .models import ADMIN_TYPE, Branch, User, UserType
from .products import ProductAPIError, list_products, product_names
from .stock import stock_for_branch

bp = Blueprint("main", __name__)

# (view name, button label). The names match the <template id="view-..."> blocks.
ADMIN_VIEWS = [
    ("list-users", "List users"),
    ("create-user", "Create user"),
    ("modify-user", "Modify user"),
    ("change-password", "Change password"),
    ("change-branch", "Change branch"),
    ("delete-user", "Delete user"),
]
COMMON_VIEWS = [
    ("view-stock", "View stock"),
    ("add-stock", "Add stock"),
    ("remove-stock", "Remove stock"),
]


@bp.route("/")
@login_required
def index():
    if current_user.is_admin:
        users = db_session.scalars(
            select(User)
            .options(joinedload(User.user_type), joinedload(User.branch))
            .order_by(User.deleted_at.is_not(None), User.username)
        ).all()
        active = [u for u in users if u.is_active]
        return render_template(
            "dashboard.html",
            views=ADMIN_VIEWS,
            users=users,
            active_users=active,
            common_users=[u for u in active if not u.is_admin],
            common_types=db_session.scalars(
                select(UserType).where(UserType.type_name != ADMIN_TYPE).order_by(UserType.user_type_id)
            ).all(),
            branches=db_session.scalars(select(Branch).order_by(Branch.branch_name)).all(),
        )

    try:
        catalog = list_products()
    except ProductAPIError:
        catalog = None  # the Add stock form falls back to typing a SKU

    stock = stock_for_branch(current_user.branch_id)
    return render_template(
        "dashboard.html",
        views=COMMON_VIEWS,
        stock=stock,
        catalog=catalog,
        names=product_names([item.sku for item in stock], catalog),
    )


@bp.get("/session-user")
def session_user():
    """Show only the signed-in name on the public homepage."""
    return jsonify(username=current_user.username if current_user.is_authenticated else None)


@bp.route("/health")
def health():
    try:
        db_session.execute(text("SELECT 1"))
    except Exception:
        return jsonify(status="unavailable"), 503
    return jsonify(status="ok")
