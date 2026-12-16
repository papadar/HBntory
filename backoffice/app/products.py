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
# Upper bound on pages read for one catalogue. The loop always moves forward by the number of
# products received, but an API that ignores `offset` (or reports a huge `count`) could still
# keep it going for ever, so stop and report an error instead.
MAX_PAGES = 1000

_catalog_cache = {"at": 0.0, "items": None}
_name_cache = {}  # sku -> (time fetched, name or None), for products missing from the catalogue


class ProductAPIError(Exception):
    """The Product API could not be reached or gave an unexpected answer."""


def _valid_sku(value):
    """A SKU from the Product API must be a non-empty string; anything else is skipped."""
    return isinstance(value, str) and value.strip() != ""


def product_exists(sku):
    """True if the Product API returns this product, False if it says there is no such product.

    A 200 status alone isn't trusted: the body must be a JSON object describing the same SKU.
    That stops a proxy error page, an HTML fallback page or a different product from being
    taken as proof that the SKU exists. Raises ProductAPIError when the API can't be reached
    or its answer can't be understood.
    """
    base = os.getenv("PRODUCT_API_URL", "http://localhost:5001").rstrip("/")
    try:
        with urlopen(f"{base}/api/v1/products/{quote(sku, safe='')}", timeout=TIMEOUT) as response:
            if response.status != 200:
                raise ProductAPIError(f"Product API returned status {response.status}")
            data = json.load(response)
    except HTTPError as error:
        if error.code == 404:
            return False
        raise ProductAPIError(f"Product API returned status {error.code}") from error
    except (OSError, http.client.HTTPException) as error:  # connection refused, DNS, timeout, cut off
        raise ProductAPIError("Product API could not be reached") from error
    except ValueError as error:  # not JSON (json.JSONDecodeError and UnicodeDecodeError are ValueErrors)
        raise ProductAPIError("Product API returned a response that is not JSON") from error

    if not isinstance(data, dict):
        raise ProductAPIError("Product API returned an unexpected response")
    returned = data.get("sku")
    if not _valid_sku(returned):
        raise ProductAPIError("Product API response has no SKU")
    # Only an answer about this exact SKU confirms it; a different product doesn't.
    return returned.strip().upper() == sku.strip().upper()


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
        for _ in range(MAX_PAGES):
            url = f"{base}/api/v1/products?limit={PAGE_SIZE}&offset={offset}"
            with urlopen(url, timeout=CATALOG_TIMEOUT) as response:
                data = json.load(response)
            results, count = data["results"], data["count"]
            if not isinstance(results, list) or not isinstance(count, int) or isinstance(count, bool):
                raise TypeError("unexpected catalogue page shape")
            for product in results:
                # Skip entries without a usable SKU instead of failing the whole catalogue
                # (or, later, the sort) because of one bad record.
                if not isinstance(product, dict) or not _valid_sku(product.get("sku")):
                    continue
                name = product.get("name")
                items.append({"sku": product["sku"].strip(), "name": name if isinstance(name, str) else ""})
            # Move on by what was actually received, not by the page's "limit" field: a page that
            # says "limit": 0 but still has results would otherwise never move the offset forward.
            offset += len(results)
            if not results or offset >= count:
                break
        else:
            raise ProductAPIError(f"Product API catalogue did not end after {MAX_PAGES} pages")
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as error:
        # network, cut-off response, bad JSON, unexpected shape
        raise ProductAPIError("Product API catalog could not be read") from error

    items.sort(key=lambda item: item["sku"])  # every SKU is a str here, so this can't raise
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
        with urlopen(f"{base}/api/v1/products/{quote(sku, safe='')}", timeout=CATALOG_TIMEOUT) as response:
            name = json.load(response).get("name")
        name = name if isinstance(name, str) and name else None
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
