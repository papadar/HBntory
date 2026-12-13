"""Integration checks against running Compose services (standard library only).

Run: python3 -m unittest discover -s ai_service/tests -v
Set WEB_TEST_PORT when using a website port other than 8080.
"""

import json
import os
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class WebProxyTests(unittest.TestCase):
    def create_session(self, host, origin):
        port = os.getenv("WEB_TEST_PORT", "8080")
        request = Request(
            f"http://{host}:{port}/ai/apps/my_agent/users/proxy-test/sessions",
            data=b"{}",
            headers={
                "Content-Type": "application/json",
                "Origin": origin,
                "Sec-Fetch-Site": "same-origin",
            },
        )
        return urlopen(request, timeout=15)

    def test_browser_session_creation_preserves_host_port(self):
        port = os.getenv("WEB_TEST_PORT", "8080")
        for host in ("localhost", "127.0.0.1"):
            with self.subTest(host=host):
                with self.create_session(host, f"http://{host}:{port}") as response:
                    self.assertEqual(response.status, 200)
                    self.assertTrue(json.load(response)["id"])

    def test_foreign_origin_is_rejected(self):
        with self.assertRaises(HTTPError) as error:
            self.create_session("127.0.0.1", "http://example.invalid")
        self.assertEqual(error.exception.code, 403)


if __name__ == "__main__":
    unittest.main()
