"""The backoffice must look like the public home page, and the home page must link to it."""
import re
import unittest
from pathlib import Path

from base import AppTestCase
from app import client_web_url, create_app

REPO = Path(__file__).resolve().parents[2]
HOME_CSS = REPO / "client_web" / "style.css"
HOME_PAGE = REPO / "client_web" / "index.html"
BACKOFFICE_CSS = REPO / "backoffice" / "app" / "static" / "style.css"


@unittest.skipUnless(HOME_CSS.exists(), "client_web not present")
class MatchesHomePageTests(AppTestCase):
    def test_stylesheet_is_an_exact_copy_of_the_home_page_stylesheet(self):
        # If this fails, run: cp client_web/style.css backoffice/app/static/style.css
        self.assertEqual(BACKOFFICE_CSS.read_bytes(), HOME_CSS.read_bytes())

    def test_login_page_uses_the_home_page_header_footer_and_panel(self):
        page = self.app.test_client().get("/login").data.decode()
        self.assertEqual(page.count('class="wordmark"'), 2)          # header and footer
        self.assertNotIn('class="logo"', page)
        self.assertIn('class="site-header"', page)
        self.assertIn('class="site-footer"', page)
        self.assertIn('class="home-main"', page)
        self.assertIn('class="page-intro"', page)
        self.assertIn("assistant-panel", page)
        self.assertIn('class="button button-primary"', page)
        # both stylesheets, the home page one first so the additions can build on it
        self.assertLess(page.index("static/style.css"), page.index("static/backoffice.css"))

    def test_login_page_nav_has_home_and_current_login_link_only(self):
        page = self.app.test_client().get("/login").data.decode()
        nav = page.split("<nav")[1].split("</nav>")[0]
        self.assertIn('href="http://localhost:8080/">Home</a>', nav)
        self.assertIn('href="/login" aria-current="page">Login</a>', nav)
        self.assertNotIn("Admin", nav)
        self.assertNotIn("Sign out", nav)

    def test_signed_in_nav_has_dashboard_and_sign_out(self):
        nav = self.client_for("alice").get("/").data.decode().split("<nav")[1].split("</nav>")[0]
        self.assertIn("Home</a>", nav)
        self.assertIn('aria-current="page">Dashboard</a>', nav)
        self.assertIn("Sign out", nav)
        self.assertNotIn(">Login<", nav)

    def test_both_stylesheets_are_served(self):
        client = self.app.test_client()
        for name in ("style.css", "backoffice.css"):
            response = client.get(f"/static/{name}")
            self.assertEqual(response.status_code, 200, name)
            self.assertIn("text/css", response.content_type)
            response.close()

    def test_no_inline_styles_on_login_page(self):  # the Content-Security-Policy blocks them
        self.assertNotIn("style=", self.app.test_client().get("/login").data.decode())

    def test_home_link_follows_client_web_url(self):
        app = create_app({"SECRET_KEY": "t", "CLIENT_WEB_URL": "https://hbntory.example"}, self.engine)
        page = app.test_client().get("/login").data.decode()
        self.assertIn('href="https://hbntory.example/">Home</a>', page)

    def test_client_web_url_setting_is_validated(self):
        import os
        from unittest.mock import patch
        for value, expected in [("http://web:8080/", "http://web:8080"), ("javascript:alert(1)", "http://localhost:8080"),
                                ("", "http://localhost:8080"), ("  https://x.test  ", "https://x.test")]:
            with patch.dict(os.environ, {"CLIENT_WEB_URL": value}):
                self.assertEqual(client_web_url(), expected, value)


@unittest.skipUnless(HOME_PAGE.exists(), "client_web not present")
class HomePageLinksTests(unittest.TestCase):
    nav = re.search(r"<nav.*?</nav>", HOME_PAGE.read_text(), re.S).group(0) if HOME_PAGE.exists() else ""

    def test_admin_link_is_gone(self):
        self.assertNotIn("Admin", self.nav)
        self.assertNotIn("admin.html", self.nav)

    def test_login_link_opens_the_backoffice_login_page(self):
        self.assertIn('<a href="http://localhost:8002/login">Login</a>', self.nav)
        self.assertNotIn("login.html", self.nav)

    def test_home_link_still_there(self):
        self.assertIn('href="index.html" aria-current="page">Home</a>', self.nav)


if __name__ == "__main__":
    unittest.main()
