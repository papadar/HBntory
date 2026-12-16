"""Catalog listing against a real local HTTP server (no mocks of urllib)."""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from app import products

TOTAL = 230  # forces three pages of 100


class Handler(BaseHTTPRequestHandler):
    broken = False
    truncated = False
    detail_calls = []

    def do_GET(self):
        if Handler.broken:
            self.send_response(500); self.end_headers(); return
        if Handler.truncated:  # promise 500 bytes, send 14, hang up
            self.send_response(200); self.send_header('Content-Length', '500'); self.end_headers()
            self.wfile.write(b'{"results": ['); return
        path = urlparse(self.path).path
        if path.startswith("/api/v1/products/"):  # one product; HB-OLD-0001 is discontinued (not in the list)
            sku = unquote(path.rsplit("/", 1)[-1])
            Handler.detail_calls.append(sku)
            if sku != "HB-OLD-0001":
                self.send_response(404); self.end_headers(); return
            body = json.dumps({"sku": sku, "name": "Retired Widget"}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(body); return
        query = parse_qs(urlparse(self.path).query)
        limit, offset = int(query["limit"][0]), int(query["offset"][0])
        rows = [{"id": i, "sku": f"HB-ITM-{i:04d}", "name": f"Item {i}"} for i in range(TOTAL)][offset:offset + limit]
        body = json.dumps({"results": rows, "count": TOTAL, "limit": limit, "offset": offset}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class CatalogTests(unittest.TestCase):
    def setUp(self):
        Handler.broken = False
        Handler.truncated = False
        Handler.detail_calls = []
        products._name_cache.clear()
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        os.environ["PRODUCT_API_URL"] = f"http://127.0.0.1:{self.server.server_port}"
        products._catalog_cache.update(at=0.0, items=None)

    def tearDown(self):
        self.server.shutdown()

    def test_reads_every_page(self):
        items = products.list_products()
        self.assertEqual(len(items), TOTAL)
        self.assertEqual(items[0], {"sku": "HB-ITM-0000", "name": "Item 0"})
        self.assertEqual(items[-1]["sku"], f"HB-ITM-{TOTAL - 1:04d}")

    def test_result_is_cached_briefly(self):
        products.list_products()
        Handler.broken = True
        self.assertEqual(len(products.list_products()), TOTAL)           # served from cache
        with self.assertRaises(products.ProductAPIError):
            products.list_products(use_cache=False)                       # a fresh read fails

    def test_errors_become_product_api_error(self):
        Handler.broken = True
        with self.assertRaises(products.ProductAPIError):
            products.list_products()

    def test_cut_off_response_becomes_product_api_error(self):
        Handler.truncated = True
        with self.assertRaises(products.ProductAPIError):
            products.list_products()

    def test_unreachable_api(self):
        self.server.shutdown(); self.server.server_close()
        with self.assertRaises(products.ProductAPIError):
            products.list_products()
        self.server = HTTPServer(("127.0.0.1", 0), Handler)  # so tearDown has something to stop
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


class NameTests(unittest.TestCase):
    setUp = CatalogTests.setUp
    tearDown = CatalogTests.tearDown

    """product_names: catalogue first, then a one-off lookup for SKUs the catalogue doesn't list."""

    def names(self, skus, catalog="read"):
        catalog = products.list_products() if catalog == "read" else catalog
        return products.product_names(skus, catalog)

    def test_names_come_from_the_catalogue_without_extra_requests(self):
        self.assertEqual(self.names(["HB-ITM-0002", "HB-ITM-0001"]), {"HB-ITM-0002": "Item 2", "HB-ITM-0001": "Item 1"})
        self.assertEqual(Handler.detail_calls, [])

    def test_a_product_missing_from_the_catalogue_is_looked_up_on_its_own(self):
        self.assertEqual(self.names(["HB-OLD-0001"]), {"HB-OLD-0001": "Retired Widget"})
        self.assertEqual(Handler.detail_calls, ["HB-OLD-0001"])
        self.names(["HB-OLD-0001"])
        self.assertEqual(Handler.detail_calls, ["HB-OLD-0001"])  # second time comes from the cache

    def test_unknown_sku_gives_none_and_is_remembered(self):
        self.assertEqual(self.names(["HB-GONE-9999"]), {"HB-GONE-9999": None})
        self.names(["HB-GONE-9999"])
        self.assertEqual(Handler.detail_calls, ["HB-GONE-9999"])

    def test_no_catalogue_means_no_lookups_and_no_names(self):
        self.assertEqual(self.names(["HB-OLD-0001", "HB-ITM-0001"], catalog=None),
                         {"HB-OLD-0001": None, "HB-ITM-0001": None})
        self.assertEqual(Handler.detail_calls, [])

    def test_a_failing_detail_request_gives_none_and_is_not_remembered(self):
        catalog = products.list_products()
        Handler.broken = True
        self.assertEqual(products.product_names(["HB-OLD-0001"], catalog), {"HB-OLD-0001": None})
        Handler.broken = False
        self.assertEqual(products.product_names(["HB-OLD-0001"], catalog), {"HB-OLD-0001": "Retired Widget"})


if __name__ == "__main__":
    unittest.main()
