"""Check and display collection plans returned by the inventory server."""

from .presentation import cell, product_label


def quantities(items):
    """Add up repeated SKUs within one lookup or across collection branches."""
    totals = {}
    for item in items:
        sku = item["sku"]
        amount = item["quantity"]
        if not isinstance(sku, str) or not sku.strip() or type(amount) is not int or amount < 1:
            raise ValueError("Invalid order line")
        sku = sku.strip().upper()
        totals[sku] = totals.get(sku, 0) + amount
    return totals


def covers_order(plan, requested):
    """Every line needs either a full allocation or an explicit shortage."""
    whole = plan["branches_with_everything"]
    branches = plan["suggested_branches"]
    shortages = plan["items_not_available"]
    if not all(isinstance(rows, list) for rows in (whole, branches, shortages)):
        return False
    if whole:
        return not shortages and all(isinstance(name, str) and name for name in whole)

    allocations = []
    for branch in branches:
        if not branch["branch_name"] or not isinstance(branch["items"], list):
            return False
        allocations.extend(branch["items"])

    covered = quantities(allocations)
    for item in shortages:
        sku = item["sku"]
        available = item["total_available"]
        if item["wanted"] != requested[sku] or type(available) is not int:
            return False
        if available < covered.get(sku, 0) or available >= requested[sku]:
            return False
        covered[sku] = item["wanted"]
    return covered == requested


def remember_order(state, args, plan):
    """Only publish a plan that covers every product checked this turn."""
    state["panel_order"] = None
    state["panel_recheck"] = False
    basket = dict(state.get("panel_items") or {})
    state["panel_items"] = basket
    try:
        requested = quantities(args.get("items") or plan["order"])
        # Looking up the same product twice replaces its previous quantity.
        basket.update(requested)
        if not requested or quantities(plan["order"]) != requested or not covers_order(plan, requested):
            return
    except (KeyError, TypeError, ValueError):
        # An incomplete result must never replace the user's entire order.
        return

    if requested == basket:
        state["panel_order"] = plan
    else:
        state["panel_recheck"] = True


def format_order(plan, names=None):
    """Build the table from the verified quantities, without model arithmetic."""
    names = names or {}
    items = plan["order"]
    summary = ", ".join(
        f"{item['quantity']} × {cell(names.get(item['sku']) or item['sku'])}" for item in items
    )
    whole = plan["branches_with_everything"]
    branches = plan["suggested_branches"]
    shortages = plan["items_not_available"]

    lines = []
    if whole:
        lines.append("Choose **one** of these branches to collect your entire order:")
        branches = [{"branch_name": name, "items": items} for name in whole]
    elif branches:
        lines.append("**Part of your order is available.**" if shortages else "Collect your order from these branches:")

    if branches:
        lines.extend(["", "| Branch | Product | Collect |", "| --- | --- | --- |"])
        for branch in branches:
            for item in branch["items"]:
                lines.append(f"| {cell(branch['branch_name'])} | {product_label(item['sku'], names)} | {item['quantity']} |")

    if shortages:
        lines.extend(["", "**These products cannot be supplied in full across all branches:**", "",
                      "| Product | Requested | Total available | Shortfall |", "| --- | --- | --- | --- |"])
        for item in shortages:
            wanted = item["wanted"]
            available = item["total_available"]
            lines.append(f"| {product_label(item['sku'], names)} | {wanted} | {available} | {wanted - available} |")
    return "\n".join(lines).strip(), summary
