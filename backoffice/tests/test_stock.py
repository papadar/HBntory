"""Common-user stock management."""
from unittest.mock import patch

from base import SKU, AppTestCase
from app.products import ProductAPIError

KNOWN = {SKU, "HB-KBD-4101"}


class StockTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.alice = self.client_for("alice")  # staff, Melbourne
        patcher = patch("app.stock.product_exists", side_effect=lambda sku: sku in KNOWN)
        self.product_api = patcher.start()
        self.addCleanup(patcher.stop)

    def add(self, sku=SKU, quantity=2, client=None, **extra):
        return (client or self.alice).post("/stock/add", follow_redirects=True,
                                           data={"sku": sku, "quantity": quantity, **extra})

    def remove(self, sku=SKU, quantity=2, client=None, **extra):
        return (client or self.alice).post("/stock/remove", follow_redirects=True,
                                           data={"sku": sku, "quantity": quantity, **extra})

    # --- view ---
    def test_common_user_sees_stock_buttons_for_their_branch_only(self):
        page = self.alice.get("/").data.decode()
        for label in ("View stock", "Add stock", "Remove stock"):
            self.assertIn(label, page)
        for label in ("Create user", "Delete user", "List users"):
            self.assertNotIn(label, page)
        self.assertIn("Stock at Melbourne", page)
        self.assertNotIn("Geelong", page.split("Stock at")[1].split("</table>")[0])

    # --- view: item names ---
    def view_stock_table(self):
        page = self.alice.get("/").data.decode()
        return page.split('id="view-view-stock"')[1].split("</template>")[0]

    def test_view_stock_has_an_item_name_column(self):
        table = self.view_stock_table()
        self.assertIn("<th>SKU</th><th>Item name</th><th>Quantity</th>", table)
        self.assertIn("<td>HB-MON-2102</td><td>27in Monitor</td><td>5</td>", table)

    def test_view_stock_names_a_product_missing_from_the_catalogue(self):
        from sqlalchemy.orm import Session
        from app.models import BranchStock
        with Session(self.engine) as s:
            s.add(BranchStock(branch_id=self.melbourne, sku="HB-OLD-0001", quantity=2)); s.commit()
        with patch("app.products._lookup_name", return_value="Retired Widget") as lookup:
            table = self.view_stock_table()
        self.assertIn("<td>HB-OLD-0001</td><td>Retired Widget</td><td>2</td>", table)
        lookup.assert_called_once_with("HB-OLD-0001")  # the stocked, catalogued SKU needs no extra lookup

    def test_view_stock_still_works_when_names_are_unavailable(self):
        self.list_products.side_effect = ProductAPIError("down")
        table = self.view_stock_table()
        self.assertIn("<td>HB-MON-2102</td><td>-</td><td>5</td>", table)

    def test_times_are_sent_as_utc_for_the_browser_to_localise(self):
        table = self.view_stock_table()
        self.assertRegex(table, r'<time datetime="\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ" data-local="datetime">\d{4}-\d\d-\d\d \d\d:\d\d UTC</time>')

    # --- add: catalog ---
    def test_add_stock_lists_every_product_from_the_api_not_just_stocked_ones(self):
        page = self.alice.get("/").data.decode()
        form = page.split('id="view-add-stock"')[1].split("</template>")[0]
        for sku in ("HB-KBD-4101", "HB-LAP-1001", "HB-MON-2102"):  # Melbourne only holds HB-MON-2102
            self.assertIn(f'value="{sku}"', form)
        self.assertIn("Laptop Pro 14", form)
        self.assertIn("<select", form)

    def test_add_stock_falls_back_to_typing_when_the_catalog_is_unavailable(self):
        self.list_products.side_effect = ProductAPIError("down")
        form = self.alice.get("/").data.decode().split('id="view-add-stock"')[1].split("</template>")[0]
        self.assertIn('type="text"', form)
        self.assertIn("unavailable right now", form)
        self.assertIn("HB-MON-2102", form)  # in-stock SKUs are still suggested

    # --- add ---
    def test_add_existing_sku(self):
        self.assertIn(b"Added 2 of HB-MON-2102", self.add().data)
        self.assertEqual(self.stock(self.melbourne), 7)

    def test_add_new_valid_sku_creates_a_row(self):
        self.add(sku="hb-kbd-4101", quantity=4)  # lower case is normalised
        self.assertEqual(self.stock(self.melbourne, "HB-KBD-4101"), 4)

    def test_add_rejects_invalid_stock(self):
        self.assertIn(b"not a product", self.add(sku="HB-FAKE-0000").data)
        self.assertIn(b"Enter a SKU", self.add(sku="drop table").data)
        self.assertIn(b"between 1 and", self.add(quantity=0).data)
        self.assertIn(b"between 1 and", self.add(quantity=-3).data)
        self.assertIn(b"whole number", self.add(quantity="2.5").data)
        self.assertIn(b"whole number", self.add(quantity="").data)
        self.assertEqual(self.stock(self.melbourne), 5)
        self.assertIsNone(self.stock(self.melbourne, "HB-FAKE-0000"))

    def test_add_is_refused_when_product_api_is_down(self):
        self.product_api.side_effect = ProductAPIError("down")
        self.assertIn(b"Product API is unavailable", self.add().data)
        self.assertEqual(self.stock(self.melbourne), 5)

    def test_add_cannot_exceed_the_per_sku_limit(self):
        for _ in range(9):
            self.add(quantity=100000)
        self.add(quantity=99995)                       # exactly reaches the limit
        self.assertEqual(self.stock(self.melbourne), 1_000_000)
        self.assertIn(b"at most 1,000,000", self.add(quantity=1).data)
        self.assertEqual(self.stock(self.melbourne), 1_000_000)

    # --- remove ---
    def test_remove_stock(self):
        self.assertIn(b"Removed 2 of HB-MON-2102", self.remove().data)
        self.assertEqual(self.stock(self.melbourne), 3)

    def test_remove_all_stock_is_allowed(self):
        self.remove(quantity=5)
        self.assertEqual(self.stock(self.melbourne), 0)

    def test_cannot_remove_more_than_available(self):
        self.assertIn(b"Only 5 of HB-MON-2102 in stock", self.remove(quantity=6).data)
        self.assertEqual(self.stock(self.melbourne), 5)

    def test_cannot_remove_stock_the_branch_does_not_hold(self):
        self.assertIn(b"holds no HB-KBD-4101", self.remove(sku="HB-KBD-4101", quantity=1).data)
        self.assertIsNone(self.stock(self.melbourne, "HB-KBD-4101"))

    def test_remove_rejects_bad_quantities(self):
        for bad in ("0", "-1", "abc", ""):
            self.remove(quantity=bad)
        self.assertEqual(self.stock(self.melbourne), 5)

    def test_remove_list_hides_zero_stock_and_page_has_no_inline_styles(self):
        self.remove(quantity=5)  # Melbourne now holds 0
        page = self.alice.get("/").data.decode()
        self.assertIn("holds no stock to remove", page)
        self.assertNotIn("style=", page)  # the Content-Security-Policy blocks inline styles

    # --- other branches ---
    def test_cannot_operate_on_another_branch(self):
        # Even if the request names Geelong's branch id, the user's own branch is what changes.
        self.remove(quantity=1, branch_id=self.geelong)
        self.add(quantity=1, branch_id=self.geelong)
        self.assertEqual(self.stock(self.geelong), 3)       # Geelong untouched
        self.assertEqual(self.stock(self.melbourne), 5)     # -1 and +1 landed on Melbourne

    def test_moving_a_user_moves_which_branch_they_operate_on(self):
        admin = self.client_for("admin")
        admin.post("/users/branch", data={"user_id": self.user("alice").user_id, "branch_id": self.geelong})
        self.remove(quantity=1)  # alice's open session now acts on Geelong
        self.assertEqual(self.stock(self.geelong), 2)
        self.assertEqual(self.stock(self.melbourne), 5)

    # --- admin and signed-out users ---
    def test_admin_cannot_manage_stock(self):
        admin = self.client_for("admin")
        self.assertEqual(admin.post("/stock/add", data={"sku": SKU, "quantity": 1}).status_code, 403)
        self.assertEqual(admin.post("/stock/remove", data={"sku": SKU, "quantity": 1}).status_code, 403)
        self.assertEqual(self.stock(self.melbourne), 5)

    def test_signed_out_users_cannot_change_stock(self):
        client = self.app.test_client()
        self.assertEqual(client.post("/stock/add", data={"sku": SKU, "quantity": 1}).status_code, 302)
        self.assertEqual(client.post("/stock/remove", data={"sku": SKU, "quantity": 1}).status_code, 302)
        self.assertEqual(self.stock(self.melbourne), 5)


if __name__ == "__main__":
    import unittest
    unittest.main()
