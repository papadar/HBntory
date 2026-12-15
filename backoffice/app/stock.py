"""Stock changes for common users. Always applied to the signed-in user's own branch."""
import re

from flask import Blueprint, flash, redirect, request, url_for
from flask_login import current_user
from sqlalchemy import func, select, update
from sqlalchemy.dialects import postgresql, sqlite

from . import db_session
from .models import BranchStock
from .permissions import common_user_required
from .products import ProductAPIError, product_exists

bp = Blueprint("stock", __name__, url_prefix="/stock")

SKU_RE = re.compile(r"[A-Z0-9]+(-[A-Z0-9]+)+")  # for example HB-LAP-1001
MAX_PER_OPERATION = 100_000
MAX_STOCK = 1_000_000  # per SKU per branch; keeps quantities far below the INTEGER limit


def stock_for_branch(branch_id):
    return db_session.scalars(
        select(BranchStock).where(BranchStock.branch_id == branch_id).order_by(BranchStock.sku)
    ).all()


def add_stock(branch_id, sku, quantity):
    """Add stock in one statement. Returns the new quantity, or None if it would exceed MAX_STOCK."""
    insert = postgresql.insert if db_session.get_bind().dialect.name == "postgresql" else sqlite.insert
    statement = (
        insert(BranchStock)
        .values(branch_id=branch_id, sku=sku, quantity=quantity)
        .on_conflict_do_update(
            index_elements=[BranchStock.branch_id, BranchStock.sku],
            set_={"quantity": BranchStock.quantity + quantity, "updated_at": func.now()},
            where=BranchStock.quantity + quantity <= MAX_STOCK,
        )
        .returning(BranchStock.quantity)
    )
    return db_session.scalar(statement)


def remove_stock(branch_id, sku, quantity):
    """Remove stock only if enough is held (checked inside the UPDATE, so it is race-safe).

    Returns the new quantity, or None if the branch doesn't hold enough.
    """
    statement = (
        update(BranchStock)
        .where(
            BranchStock.branch_id == branch_id,
            BranchStock.sku == sku,
            BranchStock.quantity >= quantity,
        )
        .values(quantity=BranchStock.quantity - quantity, updated_at=func.now())
        .returning(BranchStock.quantity)
    )
    return db_session.scalar(statement)


def _back(view):
    return redirect(url_for("main.index", _anchor=view))


def _fail(view, message):
    flash(message, "error")
    return _back(view)


def _read_form():
    """Return (sku, quantity, error)."""
    sku = request.form.get("sku", "").strip().upper()
    if not SKU_RE.fullmatch(sku):
        return None, None, "Enter a SKU like HB-LAP-1001."
    try:
        quantity = int(request.form.get("quantity", ""))
    except ValueError:
        return None, None, "Quantity must be a whole number."
    if not 1 <= quantity <= MAX_PER_OPERATION:
        return None, None, f"Quantity must be between 1 and {MAX_PER_OPERATION:,}."
    return sku, quantity, None


# The branch always comes from the signed-in user, never from the request,
# so a common user can't touch another branch's stock.
@bp.post("/add")
@common_user_required
def add():
    sku, quantity, error = _read_form()
    if error:
        return _fail("add-stock", error)

    try:
        known = product_exists(sku)
    except ProductAPIError:
        return _fail("add-stock", "The Product API is unavailable, so the SKU could not be checked. Try again shortly.")
    if not known:
        return _fail("add-stock", f"{sku} is not a product in the Product API.")

    new_quantity = add_stock(current_user.branch_id, sku, quantity)
    if new_quantity is None:
        db_session.rollback()
        return _fail("add-stock", f"A branch can hold at most {MAX_STOCK:,} of one product.")
    db_session.commit()
    flash(f"Added {quantity} of {sku}. {current_user.branch.branch_name} now holds {new_quantity}.", "success")
    return _back("add-stock")


@bp.post("/remove")
@common_user_required
def remove():
    sku, quantity, error = _read_form()
    if error:
        return _fail("remove-stock", error)

    new_quantity = remove_stock(current_user.branch_id, sku, quantity)
    if new_quantity is None:
        held = db_session.scalar(
            select(BranchStock.quantity).where(
                BranchStock.branch_id == current_user.branch_id, BranchStock.sku == sku
            )
        )
        db_session.rollback()
        if held is None:
            return _fail("remove-stock", f"{current_user.branch.branch_name} holds no {sku}.")
        return _fail("remove-stock", f"Only {held} of {sku} in stock, so {quantity} can't be removed.")
    db_session.commit()
    flash(f"Removed {quantity} of {sku}. {current_user.branch.branch_name} now holds {new_quantity}.", "success")
    return _back("remove-stock")
