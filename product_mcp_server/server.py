"""
HBntory Product MCP Server.

Bridge between the AI agent and the external Product API.
The agent calls these tools; the tools call the Product API and
return the results. The agent never calls the Product API directly.
"""

import os
import re

import httpx
import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel, Field
from mcp.server.mcpserver import MCPServer

# ---------- Settings (read from .env through docker-compose) ----------
PRODUCT_API_URL = os.getenv("PRODUCT_API_URL", "http://localhost:5001")
MCP_PORT = int(os.getenv("MCP_PORT", "8001"))
REQUEST_TIMEOUT = 10  # seconds to wait for the Product API before giving up

# A product identifier is a number (1) or a SKU: groups of letters or digits joined by dashes
# (HB-LAP-1001). Anything else is rejected before calling the Product API.
VALID_PRODUCT_ID = re.compile(r"[0-9]+|[A-Za-z0-9]+(-[A-Za-z0-9]+)+")

# Database connection for the read-only stock tools.
# MCP_DB_USER can only SELECT from branches and branch_stock.
DB_SETTINGS = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": os.getenv("DB_PORT", "5432"),
    "dbname": os.getenv("POSTGRES_DB", "hbntory"),
    "user": os.getenv("MCP_DB_USER", "hbntory_readonly"),
    "password": os.getenv("MCP_DB_PASSWORD", ""),
    "connect_timeout": 5,
}

# ---------- The MCP server ----------
mcp = MCPServer(
    name="hbntory-products",
    instructions=(
        "Tools for HBntory product and branch stock information. "
        "Only use the data these tools return. "
        "If a tool returns an error, tell the user the information is unavailable."
    ),
)


def call_product_api(path, params=None):
    """Send a GET request to the Product API and return its JSON.

    On any failure, return a dictionary with an "error" key instead of
    crashing, so the agent can tell the user the data is unavailable.
    """
    url = f"{PRODUCT_API_URL.rstrip('/')}{path}"
    try:
        response = httpx.get(url, params=params, timeout=REQUEST_TIMEOUT)
    except httpx.TimeoutException:
        return {"error": "timeout", "message": "The Product API took too long to respond."}
    except httpx.RequestError:
        return {"error": "unavailable", "message": "The Product API could not be reached."}

    if response.status_code == 404:
        return {"error": "not_found", "message": "Product not found."}
    if response.status_code != 200:
        return {"error": "api_error", "message": f"The Product API returned status {response.status_code}."}
    try:
        return response.json()
    except ValueError:
        return {"error": "invalid_response", "message": "The Product API returned data that could not be read."}


@mcp.tool()
def list_products(search: str = "", include_discontinued: bool = False) -> dict:
    """List products from the HBntory product catalog.

        include_discontinued: Set to true to also include discontinued products.

    Returns a summary of each product: id, sku, name, category, brand, unit_price, currency.
    """
    params = {"limit": 100, "offset": 0}
    if search:
        params["q"] = search
    if include_discontinued:
        params["include_discontinued"] = "true"

    products = []
    while True:
        data = call_product_api("/api/v1/products", params)
        if "error" in data:
            return data
        for product in data["results"]:
            products.append({
                "id": product["id"],
                "sku": product["sku"],
                "name": product["name"],
                "category": product["category"],
                "brand": product["brand"],
                "unit_price": product["unit_price"],
                "currency": product["currency"],
            })
        params["offset"] += len(data["results"])  # what was received; "limit": 0 would never advance
        if not data["results"] or params["offset"] >= data["count"]:
            break

    return {"count": len(products), "products": products}


@mcp.tool()
def get_product(product_id_or_sku: str) -> dict:
    """Get full details of one product.

    Returns every field the Product API has for that product, including
    description, price, tags and supplier details.
    """
    identifier = product_id_or_sku.strip()
    if not VALID_PRODUCT_ID.fullmatch(identifier):
        return {
            "error": "invalid_identifier",
            "message": "Give a numeric product id (for example 1) or a SKU (for example HB-LAP-1001).",
        }
    return call_product_api(f"/api/v1/products/{identifier}")


def run_query(sql, params=None):
    """Run a read-only SQL query and return the rows as dictionaries.

    Returns a dictionary with an "error" key if the database can't be used.
    """
    try:
        with psycopg.connect(**DB_SETTINGS) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql, params)
                return cur.fetchall()
    except psycopg.Error:
        return {"error": "unavailable", "message": "Stock information is currently unavailable."}


@mcp.tool()
def list_branches() -> dict:
    """List every branch of the company, with its id and name.

    Use this to find the exact branch name before asking about a branch's stock.
    """
    rows = run_query("SELECT branch_id, branch_name FROM branches ORDER BY branch_name")
    if isinstance(rows, dict):
        return rows
    return {"count": len(rows), "branches": rows}


@mcp.tool()
def get_stock_by_product(sku: str) -> dict:
    """Show how many units of one product each branch holds.

    Use list_products or get_product first if you only know the name.

    Returns each branch that stocks the product with its quantity
    (0 means the branch normally carries it but is sold out), and the total."""
    rows = run_query(
        """
        SELECT b.branch_name, s.quantity
        FROM branch_stock s
        JOIN branches b ON b.branch_id = s.branch_id
        WHERE s.sku = %s
        ORDER BY s.quantity DESC, b.branch_name
        """,
        (sku.strip().upper(),),
    )
    if isinstance(rows, dict):
        return rows
    total = sum(row["quantity"] for row in rows)
    return {"sku": sku.strip().upper(), "total_quantity": total, "branches": rows}


@mcp.tool()
def get_stock_by_branch(branch_name: str, include_out_of_stock: bool = False) -> dict:
    """List the products a branch has in stock.

    eg:
        branch_name: The branch's name, for example "Geelong" (not case-sensitive).
                     Use list_branches if unsure of the exact name.
        include_out_of_stock: Set to true to also list products with quantity 0.

    Returns the SKU and quantity of each product. Use get_product for product names.
    """
    branch = run_query(
        "SELECT branch_id, branch_name FROM branches WHERE LOWER(branch_name) = LOWER(%s)",
        (branch_name.strip(),),
    )
    if isinstance(branch, dict):
        return branch
    if not branch:
        return {"error": "not_found", "message": f"No branch named '{branch_name}'. Use list_branches to see valid names."}

    min_quantity = 0 if include_out_of_stock else 1
    rows = run_query(
        """
        SELECT sku, quantity
        FROM branch_stock
        WHERE branch_id = %s AND quantity >= %s
        ORDER BY sku
        """,
        (branch[0]["branch_id"], min_quantity),
    )
    if isinstance(rows, dict):
        return rows
    return {"branch_name": branch[0]["branch_name"], "count": len(rows), "products": rows}


class OrderItem(BaseModel):
    """One line of a customer's order."""
    sku: str = Field(description="Product SKU, for example HB-LAP-1001")
    quantity: int = Field(gt=0, description="Number of units wanted (1 or more)")


@mcp.tool()
def find_branches_for_order(items: list[OrderItem]) -> dict:
    """Find which branch or branches can supply a whole order.

    eg:
        items: The products and quantities wanted, for example
               [{"sku": "HB-LAP-1001", "quantity": 3}, {"sku": "HB-KBD-4101", "quantity": 2}].

    Returns:
        branches_with_everything: branches that can supply every item on their own.
        suggested_branches: if no single branch can, the branches to visit and exactly
            how many of each product to get at each one. A product may be split
            across branches when no single branch has enough of it.
        items_not_available: products that all branches together don't have enough of,
            with how many exist in total.
        details: what each branch holds for each item.
    """
    if not items:
        return {"error": "invalid_order", "message": "The order has no items."}

    wanted = {}
    for item in items:
        sku = item.sku.strip().upper()
        wanted[sku] = wanted.get(sku, 0) + item.quantity

    rows = run_query(
        """
        SELECT b.branch_name, s.sku, s.quantity
        FROM branch_stock s
        JOIN branches b ON b.branch_id = s.branch_id
        WHERE s.sku = ANY(%s)
        """,
        (list(wanted),),
    )
    if isinstance(rows, dict):
        return rows

    # stock[branch][sku] = quantity held
    stock = {}
    for row in rows:
        stock.setdefault(row["branch_name"], {})[row["sku"]] = row["quantity"]

    # Which items can each branch supply in full?
    can_supply = {
        branch: {sku for sku, qty in wanted.items() if held.get(sku, 0) >= qty}
        for branch, held in stock.items()
    }
    branches_with_everything = sorted(
        branch for branch, skus in can_supply.items() if skus == set(wanted)
    )

    # plan[branch][sku] = how many to collect from that branch
    plan = {}
    not_available = []

    if not branches_with_everything:
        # Step 1 - whole items: keep picking the branch that can supply
        # the most remaining items in full.
        remaining = set(wanted)
        while remaining:
            best = max(sorted(can_supply), key=lambda b: len(can_supply[b] & remaining), default=None)
            if best is None or not can_supply[best] & remaining:
                break
            for sku in sorted(can_supply[best] & remaining):
                plan.setdefault(best, {})[sku] = wanted[sku]
            remaining -= can_supply[best]

        # Step 2 - split items: no single branch has enough, so combine branches.
        for sku in sorted(remaining):
            total = sum(held.get(sku, 0) for held in stock.values())
            if total < wanted[sku]:
                not_available.append({"sku": sku, "wanted": wanted[sku], "total_available": total})
                continue
            # Prefer branches already being visited, then the ones holding the most.
            order = sorted(
                stock,
                key=lambda b: (b not in plan, -stock[b].get(sku, 0), b),
            )
            still_needed = wanted[sku]
            for branch in order:
                take = min(stock[branch].get(sku, 0), still_needed)
                if take > 0:
                    plan.setdefault(branch, {})[sku] = take
                    still_needed -= take
                if still_needed == 0:
                    break

    suggested = [
        {
            "branch_name": branch,
            "items": [{"sku": sku, "quantity": qty} for sku, qty in sorted(items_here.items())],
        }
        for branch, items_here in plan.items()
    ]

    details = [
        {
            "branch_name": branch,
            "items": [
                {"sku": sku, "wanted": qty, "available": held.get(sku, 0), "enough": held.get(sku, 0) >= qty}
                for sku, qty in wanted.items()
            ],
        }
        for branch, held in sorted(stock.items())
    ]

    return {
        "order": [{"sku": sku, "quantity": qty} for sku, qty in wanted.items()],
        "branches_with_everything": branches_with_everything,
        "suggested_branches": suggested,
        "items_not_available": not_available,
        "details": details,
    }

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=MCP_PORT)
