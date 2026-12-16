"""Integration checks against running Compose services (standard library only).

Run: python3 -m unittest discover -s ai_service/tests -p test_web_proxy.py -v
Set WEB_TEST_PORT when using a website port other than 8080.
"""

import json
import os
import unittest
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


class WebProxyTests(unittest.TestCase):
    def create_session(self, host, origin):
        port = os.getenv("WEB_TEST_PORT", "8080")
        base = f"http://{host}:{port}"
        sessions = f"{base}/ai/apps/my_agent/users/proxy-test/sessions"
        request = Request(
            sessions,
            data=b"{}",
            headers={
                "Content-Type": "application/json",
                "Origin": origin,
                "Sec-Fetch-Site": "same-origin",
            },
        )
        with urlopen(request, timeout=15) as response:
            session_id = json.load(response)["id"]
            self.assertTrue(session_id)
            self.addCleanup(self.delete_session, f"{sessions}/{quote(session_id, safe='')}", base)
            return response.status

    def delete_session(self, url, origin):
        request = Request(
            url,
            method="DELETE",
            headers={"Origin": origin, "Sec-Fetch-Site": "same-origin"},
        )
        with urlopen(request, timeout=15):
            pass

    def test_browser_session_creation_preserves_host_port(self):
        port = os.getenv("WEB_TEST_PORT", "8080")
        for host in ("localhost", "127.0.0.1"):
            with self.subTest(host=host):
                status = self.create_session(host, f"http://{host}:{port}")
                self.assertEqual(status, 200)

    def test_foreign_origin_is_rejected(self):
        with self.assertRaises(HTTPError) as error:
            self.create_session("127.0.0.1", "http://example.invalid")
        with error.exception as response:
            self.assertEqual(response.code, 403)


if __name__ == "__main__":
    unittest.main()
