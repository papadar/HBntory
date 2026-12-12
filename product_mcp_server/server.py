"""
HBntory Product MCP Server.

Bridge between the AI agent and the external Product API.
The agent calls these tools; the tools call the Product API and
return the results. The agent never calls the Product API directly.
"""

import os

import httpx
from mcp.server.mcpserver import MCPServer

# ---------- Settings (read from .env through docker-compose) ----------
PRODUCT_API_URL = os.getenv("PRODUCT_API_URL", "http://localhost:5001")
MCP_PORT = int(os.getenv("MCP_PORT", "8001"))
REQUEST_TIMEOUT = 10  # seconds to wait for the Product API before giving up

# ---------- The MCP server ----------
mcp = MCPServer(
    name="hbntory-products",
    instructions=(
        "Tools for HBntory product information. "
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
    return response.json()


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
        params["offset"] += data["limit"]
        if params["offset"] >= data["count"]:
            break

    return {"count": len(products), "products": products}


@mcp.tool()
def get_product(product_id_or_sku: str) -> dict:
    """Get full details of one product.

    Returns every field the Product API has for that product, including
    description, price, tags and supplier details.
    """
    return call_product_api(f"/api/v1/products/{product_id_or_sku}")


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=MCP_PORT)
