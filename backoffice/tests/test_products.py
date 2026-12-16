"""Catalog listing against a real local HTTP server (no mocks of urllib)."""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlparse

from app import products

TOTAL = 230  # forces three pages of 100


class Handler(BaseHTTPRequestHandler):
    broken = False
    truncated = False
    detail_calls = []
    reported_limit = None   # if set, every page reports this "limit" instead of the real one
    ignore_offset = False   # if True, every page is the first page
    extra_rows = []         # malformed rows placed at the start of the catalogue
    reported_count = None   # if set, every page reports this "count" instead of the real one
    detail_reply = None     # (status, content type, body bytes) for every single-product request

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
            if Handler.detail_reply is not None:
                status, content_type, body = Handler.detail_reply
                self.send_response(status); self.send_header("Content-Type", content_type); self.end_headers()
                self.wfile.write(body); return
            if sku != "HB-OLD-0001":
                self.send_response(404); self.end_headers(); return
            body = json.dumps({"sku": sku, "name": "Retired Widget"}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(body); return
        query = parse_qs(urlparse(self.path).query)
        limit, offset = int(query["limit"][0]), int(query["offset"][0])
        if Handler.ignore_offset:
            offset = 0
        catalogue = Handler.extra_rows + [{"id": i, "sku": f"HB-ITM-{i:04d}", "name": f"Item {i}"} for i in range(TOTAL)]
        rows = catalogue[offset:offset + limit]
        reported = limit if Handler.reported_limit is None else Handler.reported_limit
        count = len(catalogue) if Handler.reported_count is None else Handler.reported_count
        body = json.dumps({"results": rows, "count": count, "limit": reported, "offset": offset}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class CatalogTests(unittest.TestCase):
    def setUp(self):
        Handler.broken = False
        Handler.truncated = False
        Handler.detail_calls = []
        Handler.reported_limit = None
        Handler.ignore_offset = False
        Handler.extra_rows = []
        Handler.reported_count = None
        Handler.detail_reply = None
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

    # --- pagination that doesn't advance ---
    def _list_with_deadline(self, seconds=10):
        """Run list_products in a thread so a regression shows up as a failure, not a hung test run."""
        outcome = {}

        def run():
            try:
                outcome["items"] = products.list_products(use_cache=False)
            except Exception as error:  # noqa: BLE001 - handed back to the test
                outcome["error"] = error

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        worker.join(seconds)
        self.assertFalse(worker.is_alive(), "list_products did not finish (pagination loop)")
        return outcome

    def test_limit_zero_with_results_still_reads_every_page(self):
        Handler.reported_limit = 0
        outcome = self._list_with_deadline()
        self.assertNotIn("error", outcome)
        self.assertEqual(len(outcome["items"]), TOTAL)

    def test_a_reported_limit_smaller_than_the_page_does_not_duplicate_products(self):
        Handler.reported_limit = 7
        items = self._list_with_deadline()["items"]
        self.assertEqual(len(items), TOTAL)
        self.assertEqual(len({item["sku"] for item in items}), TOTAL)

    def test_an_api_that_ignores_offset_is_an_error_not_a_hang(self):
        Handler.ignore_offset = True
        Handler.reported_count = 10 ** 9
        with patch.object(products, "MAX_PAGES", 5):
            outcome = self._list_with_deadline()
        self.assertIsInstance(outcome.get("error"), products.ProductAPIError)

    def test_non_numeric_count_is_an_error(self):
        with patch.object(products, "json") as fake_json:
            fake_json.load.return_value = {"results": [{"sku": "HB-ITM-0001"}], "count": "lots", "limit": 100}
            with self.assertRaises(products.ProductAPIError):
                products.list_products(use_cache=False)

    # --- SKUs of the wrong type ---
    def test_invalid_skus_are_skipped_and_the_rest_sorted(self):
        Handler.extra_rows = [
            {"sku": None, "name": "No SKU"},
            {"sku": 12345, "name": "Numeric SKU"},
            {"sku": ["HB-ITM-0001"], "name": "List SKU"},
            {"sku": "", "name": "Empty SKU"},
            {"sku": "   ", "name": "Blank SKU"},
            {"name": "Missing SKU"},
            "not-an-object",
            None,
            {"sku": "HB-AAA-0001", "name": None},   # valid SKU, unusable name
        ]
        items = products.list_products(use_cache=False)
        self.assertEqual(len(items), TOTAL + 1)
        self.assertEqual(items[0], {"sku": "HB-AAA-0001", "name": ""})
        self.assertTrue(all(isinstance(item["sku"], str) for item in items))
        self.assertEqual([item["sku"] for item in items], sorted(item["sku"] for item in items))


class ProductExistsTests(unittest.TestCase):
    """product_exists must read the body, not just trust a 200 status."""
    setUp = CatalogTests.setUp
    tearDown = CatalogTests.tearDown

    def reply(self, body, status=200, content_type="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        Handler.detail_reply = (status, content_type, body)

    def test_matching_product_exists(self):
        self.reply({"id": 7, "sku": "HB-LAP-1001", "name": "Laptop Pro 14"})
        self.assertTrue(products.product_exists("HB-LAP-1001"))

    def test_sku_comparison_ignores_case_and_spaces(self):
        self.reply({"sku": " hb-lap-1001 "})
        self.assertTrue(products.product_exists("HB-LAP-1001"))

    def test_404_means_it_does_not_exist(self):
        self.assertFalse(products.product_exists("HB-NOPE-0001"))

    def test_a_different_product_does_not_count(self):
        self.reply({"sku": "HB-MON-2102", "name": "27in Monitor"})
        self.assertFalse(products.product_exists("HB-LAP-1001"))

    def test_html_with_200_is_an_error(self):
        self.reply(b"<!doctype html><title>Welcome</title>", content_type="text/html")
        with self.assertRaises(products.ProductAPIError):
            products.product_exists("HB-LAP-1001")

    def test_empty_body_with_200_is_an_error(self):
        self.reply(b"")
        with self.assertRaises(products.ProductAPIError):
            products.product_exists("HB-LAP-1001")

    def test_json_that_is_not_an_object_is_an_error(self):
        for body in ([{"sku": "HB-LAP-1001"}], "HB-LAP-1001", True, None):
            with self.subTest(body=body):
                self.reply(body)
                with self.assertRaises(products.ProductAPIError):
                    products.product_exists("HB-LAP-1001")

    def test_object_without_a_usable_sku_is_an_error(self):
        for body in ({}, {"error": "not found"}, {"sku": None}, {"sku": 1001}, {"sku": ""}):
            with self.subTest(body=body):
                self.reply(body)
                with self.assertRaises(products.ProductAPIError):
                    products.product_exists("HB-LAP-1001")

    def test_other_success_status_is_an_error(self):
        self.reply({"sku": "HB-LAP-1001"}, status=204)
        with self.assertRaises(products.ProductAPIError):
            products.product_exists("HB-LAP-1001")

    def test_server_error_is_an_error(self):
        Handler.broken = True
        with self.assertRaises(products.ProductAPIError):
            products.product_exists("HB-LAP-1001")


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
