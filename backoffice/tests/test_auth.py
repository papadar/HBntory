"""Login tests. Run from backoffice/: python -m unittest discover -s tests -v

They use an in-memory SQLite database, so no PostgreSQL is needed.
"""
import unittest

from argon2 import PasswordHasher
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import create_app
from app.models import Base, Branch, User, UserType

PASSWORD = "correct horse battery staple"


class LoginTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
        Base.metadata.create_all(engine)
        with Session(engine) as s:
            branch, admin = Branch(branch_name="Geelong"), UserType(type_name="admin")
            s.add_all([branch, admin])
            s.flush()
            s.add(User(username="admin", password_hash=PasswordHasher().hash(PASSWORD),
                       user_type_id=admin.user_type_id, branch_id=branch.branch_id))
            s.commit()
        app = create_app({"SECRET_KEY": "test", "TESTING": True, "WTF_CSRF_ENABLED": False}, engine)
        self.client = app.test_client()

    def login(self, username="admin", password=PASSWORD, **extra):
        return self.client.post("/login", data={"username": username, "password": password, **extra})

    def test_dashboard_requires_login(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login?next=%2F", response.headers["Location"])

    def test_good_login_reaches_dashboard(self):
        self.assertEqual(self.login().status_code, 302)
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"admin", response.data)

    def test_wrong_password_and_unknown_user_look_the_same(self):
        wrong = self.login(password="nope")
        unknown = self.login(username="ghost")
        self.assertEqual((wrong.status_code, unknown.status_code), (401, 401))
        self.assertIn(b"Invalid username or password.", wrong.data)
        self.assertIn(b"Invalid username or password.", unknown.data)
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_next_redirect_stays_on_site(self):
        self.assertEqual(self.login(next="//evil.example").headers["Location"], "/")

    def test_logout_ends_session(self):
        self.login()
        self.assertEqual(self.client.post("/logout").status_code, 302)
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_session_user_follows_login_and_logout(self):
        self.assertEqual(self.client.get("/session-user").json, {"username": None})
        self.login()
        result = self.client.get("/session-user")
        self.assertEqual(result.json, {"username": "Admin"})
        self.assertTrue(result.cache_control.no_store)
        self.client.post("/logout")
        self.assertEqual(self.client.get("/session-user").json, {"username": None})

    def test_health(self):
        self.assertEqual(self.client.get("/health").json, {"status": "ok"})


if __name__ == "__main__":
    unittest.main()
