"""Render verified catalogue and stock fields using the website's Markdown subset."""
import re


def cell(value):
    # The website's table parser splits on literal pipes and newlines.
    return " ".join(str(value).split()).replace("|", "｜")


def product_label(sku, names):
    name = names.get(sku)
    return f"{cell(name)} ({cell(sku)})" if name else cell(sku)


def price(product):
    amount = product.get("unit_price")
    if isinstance(amount, (float, int)) and product.get("currency"):
        return f"{amount:,.2f} {cell(product['currency'])}"
    return ""


def product_details(product):
    lines = [f"**{cell(product['name'])}** ({cell(product['sku'])})"]
    facts = [product.get("brand"), product.get("category"), price(product)]
    if product.get("weight_kg") is not None:
        facts.append(f"{product['weight_kg']} kg")
    if product.get("discontinued"):
        facts.append("Discontinued")
    lines.append(" · ".join(cell(value) for value in facts if value))
    if product.get("description"):
        lines.append(cell(product["description"]))
    if product.get("supplier_name"):
        lines.append(f"Supplier: {cell(product['supplier_name'])}")
    return "\n".join(filter(None, lines))


def stock_table(rows, names):
    lines = ["| Branch | Product | Quantity |", "| --- | --- | ---: |"]
    for row in rows:
        label = product_label(row["sku"], names)
        lines.append(f"| {cell(row['branch_name'])} | {label} | {row['quantity']} |")
    return "\n".join(lines)


def format_answer(state, message):
    """Keep the summary for the request and put the actual answer in the body."""
    question = state.get("panel_request") or state.get("question", "")
    names = state.get("product_names", {})
    products = state.get("details", {})
    stock = state.get("stock_results", {})
    if stock:
        rows = {}
        for result in stock.values():
            if "branch_name" in result:
                entries = (dict(p, branch_name=result["branch_name"]) for p in result["products"])
            else:
                entries = (dict(b, sku=result["sku"]) for b in result["branches"])
            for row in entries:
                rows[row["branch_name"], row["sku"]] = row
        if rows:
            # A plain branch listing needs only the table. Keep comparisons,
            # filtered requests and calculations above the supporting rows.
            if (len(stock) == 1 and "branch_name" in next(iter(stock.values()))
                    and re.match(r"(what|which|list|show me) (products|items) (are |can i find )?"
                                 r"(available |in stock )?(at|in) ", question, re.I)):
                message = ""
            return (message.strip() + "\n\n" + stock_table(rows.values(), names)).strip(), question
        labels = [product_label(r["sku"], names) for r in stock.values() if "sku" in r]
        if labels:
            return f"No branch stock recorded for {', '.join(labels)}.", question
        return message, question
    if products:
        facts = "\n\n".join(product_details(p) for p in products.values())
        if re.search(r"\b(details?|information|info|specs?|tell me about|describe)\b", question, re.I):
            return facts, question
        return f"{message}\n\n{facts}", question
    matches = state.get("catalog_matches", [])
    if matches and not all(p["sku"] in message and p["name"] in message for p in matches):
        lines = ["| Product | Unit price |", "| --- | --- |"]
        for product in matches:
            lines.append(f"| {product_label(product['sku'], names)} | {price(product) or '—'} |")
        return message + "\n\n" + "\n".join(lines), question
    return message, question
