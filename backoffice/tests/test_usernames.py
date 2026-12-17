"""Usernames are stored in lowercase. Run from backoffice/: python -m unittest discover -s tests -v"""
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import User
from base import PASSWORD, AppTestCase


class LowercaseUsernameTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.client_for("admin")

    def stored_names(self):
        with Session(self.engine) as s:
            return set(s.scalars(select(User.username)))

    def test_create_converts_capitals_to_lowercase(self):
        response = self.admin.post("/users/create", follow_redirects=True, data={
            "username": "Carol.Smith", "password": "a-long-password", "confirm": "a-long-password",
            "user_type_id": self.staff_type, "branch_id": self.geelong})
        self.assertIn(b"Created user carol.smith", response.data)
        self.assertIn("carol.smith", self.stored_names())
        self.assertNotIn("Carol.Smith", self.stored_names())

    def test_modify_converts_capitals_to_lowercase(self):
        alice = self.user("alice")
        response = self.admin.post("/users/modify", follow_redirects=True, data={
            "user_id": alice.user_id, "username": "ALICE-W", "user_type_id": self.staff_type})
        self.assertIn(b"Updated user alice-w", response.data)
        self.assertEqual(self.user("alice-w").user_id, alice.user_id)

    def test_sign_in_accepts_any_capitalisation(self):
        for typed in ("ALICE", "Alice", " alice "):
            with self.subTest(typed=typed):
                response = self.app.test_client().post("/login", data={"username": typed, "password": PASSWORD})
                self.assertEqual(response.status_code, 302)

    def test_model_lowercases_on_assignment(self):
        with Session(self.engine) as s:
            user = s.scalar(select(User).where(User.username == "bob"))
            user.username = "BoB"
            s.commit()
        self.assertIn("bob", self.stored_names())

    def test_database_rejects_capitals_written_directly(self):
        with Session(self.engine) as s, self.assertRaises(IntegrityError):
            s.execute(text(
                "INSERT INTO users (username, password_hash, user_type_id, branch_id) "
                "VALUES ('Mallory', 'x', :t, :b)"), {"t": self.staff_type, "b": self.melbourne})
            s.commit()
