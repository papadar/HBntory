"""Check SKUs against the Product API. Product details are never stored here."""
import http.client
import json
import os
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

TIMEOUT = 10  # seconds
CATALOG_TIMEOUT = 5  # seconds, per page; a slow API shouldn't hold up the whole page
CATALOG_TTL = 60  # seconds a fetched catalog is reused
PAGE_SIZE = 100

_catalog_cache = {"at": 0.0, "items": None}
_name_cache = {}  # sku -> (time fetched, name or None), for products missing from the catalogue


class ProductAPIError(Exception):
    """The Product API could not be reached or gave an unexpected answer."""


def product_exists(sku):
    base = os.getenv("PRODUCT_API_URL", "http://localhost:5001").rstrip("/")
    try:
        with urlopen(f"{base}/api/v1/products/{quote(sku)}", timeout=TIMEOUT) as response:
            return response.status == 200
    except HTTPError as error:
        if error.code == 404:
            return False
        raise ProductAPIError(f"Product API returned status {error.code}") from error
    except OSError as error:  # connection refused, DNS failure, timeout
        raise ProductAPIError("Product API could not be reached") from error


def list_products(use_cache=True):
    """Return every active product as [{"sku": ..., "name": ...}, ...], sorted by SKU.

    Only the SKU and name are kept for display; nothing is stored in the database.
    Raises ProductAPIError if the Product API can't be read.
    """
    now = time.monotonic()
    if use_cache and _catalog_cache["items"] is not None and now - _catalog_cache["at"] < CATALOG_TTL:
        return _catalog_cache["items"]

    base = os.getenv("PRODUCT_API_URL", "http://localhost:5001").rstrip("/")
    items, offset = [], 0
    try:
        while True:
            url = f"{base}/api/v1/products?limit={PAGE_SIZE}&offset={offset}"
            with urlopen(url, timeout=CATALOG_TIMEOUT) as response:
                data = json.load(response)
            items.extend({"sku": p["sku"], "name": p.get("name", "")} for p in data["results"])
            offset += data["limit"]
            if offset >= data["count"] or not data["results"]:
                break
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as error:
        # network, cut-off response, bad JSON, unexpected shape
        raise ProductAPIError("Product API catalog could not be read") from error

    items.sort(key=lambda item: item["sku"])
    _catalog_cache.update(at=now, items=items)
    return items


def _lookup_name(sku):
    """Name of one product, or None if the Product API doesn't know it (or can't be read right now)."""
    now = time.monotonic()
    cached = _name_cache.get(sku)
    if cached and now - cached[0] < CATALOG_TTL:
        return cached[1]

    base = os.getenv("PRODUCT_API_URL", "http://localhost:5001").rstrip("/")
    try:
        with urlopen(f"{base}/api/v1/products/{quote(sku)}", timeout=CATALOG_TIMEOUT) as response:
            name = json.load(response).get("name") or None
    except HTTPError as error:
        if error.code != 404:
            return None  # a server problem isn't remembered, so the next page load tries again
        name = None
    except (OSError, http.client.HTTPException, ValueError, AttributeError):
        return None
    _name_cache[sku] = (now, name)
    return name


def product_names(skus, catalog):
    """Map each SKU to its product name, or None when the name isn't available.

    Names come from the catalogue first. A SKU the catalogue doesn't list (for example a
    product that has since been discontinued) is looked up on its own. If the catalogue
    itself couldn't be read (catalog is None) the API is down, so nothing else is tried.
    """
    if catalog is None:
        return {sku: None for sku in skus}
    by_sku = {item["sku"]: item["name"] for item in catalog}
    return {sku: by_sku.get(sku) or _lookup_name(sku) for sku in skus}
