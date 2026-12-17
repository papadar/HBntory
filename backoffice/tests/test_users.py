"""Admin user management. Run from backoffice/: python -m unittest discover -s tests -v"""
from base import PASSWORD, AppTestCase


class UserManagementTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.client_for("admin")

    def create(self, **overrides):
        data = {"username": "carol", "password": "a-long-password", "confirm": "a-long-password",
                "user_type_id": self.staff_type, "branch_id": self.geelong, **overrides}
        return self.admin.post("/users/create", data=data, follow_redirects=True)

    # --- list ---
    def test_admin_sees_list_users_and_no_stock_buttons(self):
        page = self.admin.get("/").data.decode()
        for label in ("List users", "Create user", "Modify user", "Change password", "Change branch", "Delete user"):
            self.assertIn(label, page)
        for label in ("Add stock", "Remove stock", "View stock"):
            self.assertNotIn(label, page)
        self.assertIn("alice", page)

    # --- admin has no branch (spec) ---
    def test_admin_has_no_branch(self):
        self.assertIsNone(self.user("admin").branch_id)
        page = self.admin.get("/").data.decode()
        self.assertIn("<strong>admin</strong>\n       (admin).", page)  # no branch after the type
        self.assertIn("<td>admin</td>\n                    <td>admin</td>\n                    <td>-</td>", page)
        self.assertNotIn('data-branch_id="None"', page)

    def test_admin_cannot_be_given_a_branch(self):
        admin = self.user("admin")
        response = self.admin.post("/users/branch", follow_redirects=True, data={
            "user_id": admin.user_id, "branch_id": self.melbourne})
        self.assertIn(b"Choose a user", response.data)
        self.assertIsNone(self.user("admin").branch_id)

    # --- create / assign branch ---
    def test_create_user_in_a_branch(self):
        self.assertIn(b"Created user carol", self.create().data)
        carol = self.user("carol")
        self.assertEqual(carol.branch_id, self.geelong)
        login = self.app.test_client().post("/login", data={"username": "carol", "password": "a-long-password"})
        self.assertEqual(login.status_code, 302)  # the new user can sign in

    def test_create_rejects_bad_input(self):
        self.assertIn(b"already taken", self.create(username="ALICE").data)  # case-insensitive
        self.assertIn(b"at least 10", self.create(password="short", confirm="short").data)
        self.assertIn(b"do not match", self.create(confirm="different-password").data)
        self.assertIn(b"3 to 50", self.create(username="a b").data)
        self.assertIn(b"Choose a branch", self.create(branch_id=999).data)
        self.assertIsNone(self.user("carol"))

    def test_cannot_create_an_admin(self):
        from sqlalchemy.orm import Session
        from sqlalchemy import select
        from app.models import UserType
        with Session(self.engine) as s:
            admin_type = s.scalar(select(UserType.user_type_id).where(UserType.type_name == "admin"))
        self.assertIn(b"Choose a user type", self.create(user_type_id=admin_type).data)
        self.assertIsNone(self.user("carol"))

    # --- modify ---
    def test_modify_user(self):
        alice = self.user("alice")
        response = self.admin.post("/users/modify", follow_redirects=True, data={
            "user_id": alice.user_id, "username": "alice2", "user_type_id": self.staff_type})
        self.assertIn(b"Updated user alice2", response.data)
        self.assertIsNotNone(self.user("alice2"))

    def test_modify_cannot_take_an_existing_name_or_touch_admin(self):
        alice, admin = self.user("alice"), self.user("admin")
        taken = self.admin.post("/users/modify", follow_redirects=True, data={
            "user_id": alice.user_id, "username": "bob", "user_type_id": self.staff_type})
        self.assertIn(b"already taken", taken.data)
        blocked = self.admin.post("/users/modify", follow_redirects=True, data={
            "user_id": admin.user_id, "username": "hacked", "user_type_id": self.staff_type})
        self.assertIn(b"Choose a user", blocked.data)
        self.assertIsNotNone(self.user("admin"))

    # --- password ---
    def test_change_password_signs_the_user_out_and_new_password_works(self):
        alice_client = self.client_for("alice")
        alice = self.user("alice")
        response = self.admin.post("/users/password", follow_redirects=True, data={
            "user_id": alice.user_id, "password": "brand-new-password", "confirm": "brand-new-password"})
        self.assertIn(b"Changed the password for alice", response.data)
        self.assertEqual(alice_client.get("/").status_code, 302)  # old session is dead
        fresh = self.app.test_client()
        self.assertEqual(fresh.post("/login", data={"username": "alice", "password": PASSWORD}).status_code, 401)
        self.assertEqual(fresh.post("/login", data={"username": "alice", "password": "brand-new-password"}).status_code, 302)

    def test_admin_can_change_own_password_and_stay_signed_in(self):
        admin = self.user("admin")
        self.admin.post("/users/password", data={
            "user_id": admin.user_id, "password": "another-long-one", "confirm": "another-long-one"})
        self.assertEqual(self.admin.get("/").status_code, 200)

    def test_password_rules(self):
        alice = self.user("alice")
        short = self.admin.post("/users/password", follow_redirects=True, data={
            "user_id": alice.user_id, "password": "short", "confirm": "short"})
        self.assertIn(b"at least 10", short.data)

    # --- branch ---
    def test_change_branch(self):
        alice = self.user("alice")
        response = self.admin.post("/users/branch", follow_redirects=True, data={
            "user_id": alice.user_id, "branch_id": self.geelong})
        self.assertIn(b"Moved alice to Geelong", response.data)
        self.assertEqual(self.user("alice").branch_id, self.geelong)

    def test_change_branch_rejects_unknown_branch(self):
        alice = self.user("alice")
        response = self.admin.post("/users/branch", follow_redirects=True, data={
            "user_id": alice.user_id, "branch_id": 999})
        self.assertIn(b"Choose a branch", response.data)
        self.assertEqual(self.user("alice").branch_id, self.melbourne)

    # --- soft delete ---
    def test_soft_delete_keeps_the_row_and_blocks_login(self):
        alice_client = self.client_for("alice")
        alice = self.user("alice")
        response = self.admin.post("/users/delete", follow_redirects=True, data={"user_id": alice.user_id})
        self.assertIn(b"Deleted user alice", response.data)
        self.assertIsNotNone(self.user("alice").deleted_at)             # row still there
        self.assertEqual(alice_client.get("/").status_code, 302)         # open session ended
        login = self.app.test_client().post("/login", data={"username": "alice", "password": PASSWORD})
        self.assertEqual(login.status_code, 401)                         # can't sign in again
        listing = self.admin.get("/").data.decode()
        self.assertRegex(listing, r'Deleted <time datetime="[\d\-T:]+Z" data-local="date">\d{4}-\d\d-\d\d</time>')
        self.assertIn(b"already taken", self.create(username="alice").data)

    def test_admin_account_cannot_be_deleted(self):
        admin = self.user("admin")
        self.admin.post("/users/delete", data={"user_id": admin.user_id})
        self.assertIsNone(self.user("admin").deleted_at)
        self.assertEqual(self.admin.get("/").status_code, 200)

    # --- access control ---
    def test_common_users_cannot_use_user_management(self):
        alice_client = self.client_for("alice")
        bob = self.user("bob")
        for path, data in [
            ("/users/create", {"username": "mallory", "password": "a-long-password", "confirm": "a-long-password",
                               "user_type_id": self.staff_type, "branch_id": self.melbourne}),
            ("/users/delete", {"user_id": bob.user_id}),
            ("/users/branch", {"user_id": bob.user_id, "branch_id": self.melbourne}),
            ("/users/password", {"user_id": bob.user_id, "password": "a-long-password", "confirm": "a-long-password"}),
            ("/users/modify", {"user_id": bob.user_id, "username": "x1x", "user_type_id": self.staff_type}),
        ]:
            self.assertEqual(alice_client.post(path, data=data).status_code, 403, path)
        self.assertIsNone(self.user("mallory"))
        self.assertIsNone(self.user("bob").deleted_at)
        self.assertEqual(self.user("bob").branch_id, self.geelong)

    def test_signed_out_requests_are_redirected(self):
        response = self.app.test_client().post("/users/create", data={})
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])


if __name__ == "__main__":
    import unittest
    unittest.main()
