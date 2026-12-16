"""Shared test setup: an in-memory SQLite database with two branches and a few users."""
import unittest
from unittest.mock import patch

from argon2 import PasswordHasher
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import create_app
from app.models import Base, Branch, BranchStock, User, UserType

PASSWORD = "correct horse battery staple"
SKU = "HB-MON-2102"
CATALOG = [
    {"sku": "HB-KBD-4101", "name": "Mechanical Keyboard"},
    {"sku": "HB-LAP-1001", "name": "Laptop Pro 14"},
    {"sku": "HB-MON-2102", "name": "27in Monitor"},
]


class AppTestCase(unittest.TestCase):
    """Users: Admin (admin, Melbourne), alice (staff, Melbourne), bob (staff, Geelong)."""

    def setUp(self):
        self.engine = create_engine(
            "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
        Base.metadata.create_all(self.engine)
        hashed = PasswordHasher().hash(PASSWORD)
        with Session(self.engine) as s:
            mel, gee = Branch(branch_name="Melbourne"), Branch(branch_name="Geelong")
            admin, manager, staff = UserType(type_name="admin"), UserType(type_name="manager"), UserType(type_name="staff")
            s.add_all([mel, gee, admin, manager, staff])
            s.flush()
            s.add_all([
                User(username="Admin", password_hash=hashed, user_type_id=admin.user_type_id, branch_id=mel.branch_id),
                User(username="alice", password_hash=hashed, user_type_id=staff.user_type_id, branch_id=mel.branch_id),
                User(username="bob", password_hash=hashed, user_type_id=staff.user_type_id, branch_id=gee.branch_id),
                BranchStock(branch_id=mel.branch_id, sku=SKU, quantity=5),
                BranchStock(branch_id=gee.branch_id, sku=SKU, quantity=3),
            ])
            s.commit()
            self.melbourne, self.geelong = mel.branch_id, gee.branch_id
            self.staff_type = staff.user_type_id
        catalog = patch("app.routes.list_products", return_value=CATALOG)
        self.list_products = catalog.start()
        self.addCleanup(catalog.stop)
        self.app = create_app({"SECRET_KEY": "test", "TESTING": True, "WTF_CSRF_ENABLED": False}, self.engine)

    def client_for(self, username):
        client = self.app.test_client()
        response = client.post("/login", data={"username": username, "password": PASSWORD})
        assert response.status_code == 302, "login failed"
        return client

    # --- database helpers (open a separate session so tests see committed data) ---
    def user(self, username):
        with Session(self.engine) as s:
            user = s.scalar(select(User).where(User.username == username))
            if user:
                s.expunge(user)
            return user

    def stock(self, branch_id, sku=SKU):
        with Session(self.engine) as s:
            return s.scalar(select(BranchStock.quantity).where(
                BranchStock.branch_id == branch_id, BranchStock.sku == sku))
