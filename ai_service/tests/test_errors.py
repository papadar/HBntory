"""AI request and catalogue checks using local tool doubles."""
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock

from ai_service.my_agent import errors, panel


class RequestTests(TestCase):
    def test_invalid_counts_before_rounding(self):
        for text in ("I need -5 monitors", "Where can I buy 0 keyboards?",
                     "I need 2.5 mechanical keyboards", "−3", "2.5", "0"):
            with self.subTest(text=text):
                self.assertEqual(errors.request_problem(text), {
                    "status": "clarification", "reason": "invalid_input", "message": errors.QUANTITY,
                })

    def test_specifications_and_prices_are_not_quantities(self):
        for text in ("I need 2.5 inch drives", "Show me USB 3.0 hubs", "Under $10.50",
                     "Add up stock in both branches", "Add two to my order", "HB-KBD-4101"):
            with self.subTest(text=text):
                self.assertIsNone(errors.request_problem(text))

    def test_unsupported_actions(self):
        for text, message in [("Add 50 keyboards to Geelong", errors.READ_ONLY),
                             ("Remove 2 from stock", errors.READ_ONLY),
                             ("Reserve 2 monitors for me at Geelong", errors.RESERVATION),
                             ("When will Geelong receive its next shipment?", errors.SHIPMENT)]:
            with self.subTest(text=text):
                self.assertEqual(errors.request_problem(text), {
                    "status": "unavailable", "reason": "unsupported", "message": message,
                })

    def test_lookup_messages(self):
        for code, tool, expected in [
            ("timeout", "list_products", "timed out"),
            ("invalid_response", "get_product", "verified"),
            ("api_error", "get_product", "product service"),
            ("unavailable", "get_product", "Product information"),
            ("unavailable", "get_stock_by_product", "Branch stock"),
            ("invalid_identifier", "get_product", "product ID"),
            ("invalid_order", "find_branches_for_order", "at least one product"),
        ]:
            with self.subTest(code=code):
                problem = errors.lookup_problem(tool, code, {})
                self.assertIn(expected, problem["message"])
                invalid = code in ("invalid_identifier", "invalid_order")
                self.assertEqual(problem["status"], "clarification" if invalid else "unavailable")
                self.assertEqual(problem["reason"], "invalid_input" if invalid else "service_error")


class VerificationTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.ctx = SimpleNamespace(state={}, actions=SimpleNamespace())
        self.detail = SimpleNamespace(name="get_product", run_async=AsyncMock())
        self.before = panel.check_stock_inputs(SimpleNamespace(get_tools=AsyncMock(return_value=[self.detail])))
        self.stock = SimpleNamespace(name="get_stock_by_product")
        self.order = SimpleNamespace(name="find_branches_for_order")
        self.valid = {"sku": "HB-MON-2102", "name": "Monitor"}

    async def test_branch_names_use_one_catalogue_call_with_sku_fallback(self):
        listing = SimpleNamespace(name="list_products", run_async=AsyncMock(
            return_value={"structuredContent": {"products": [self.valid]}}))
        after = panel.record_results(SimpleNamespace(get_tools=AsyncMock(return_value=[listing])))
        for branch in ("Geelong", "Melbourne CBD"):
            result = {"branch_name": branch, "products": [{"sku": self.valid["sku"], "quantity": 5},
                                                         {"sku": "HB-OLD-0001", "quantity": 2}]}
            await after(SimpleNamespace(name="get_stock_by_branch"), {}, self.ctx, {"structuredContent": result})
        listing.run_async.assert_awaited_once()
        reply = panel.present_response("answer", "Branch stock", "", [], self.ctx)["panel"]
        self.assertIn("| Geelong | Monitor (HB-MON-2102) | 5 |", reply["message"])
        self.assertIn("| Melbourne CBD | HB-OLD-0001 | 2 |", reply["message"])

    async def test_optional_catalogue_outage_preserves_branch_stock(self):
        listing = SimpleNamespace(name="list_products", run_async=AsyncMock(
            return_value={"structuredContent": {"error": "unavailable"}}))
        after = panel.record_results(SimpleNamespace(get_tools=AsyncMock(return_value=[listing])))
        result = {"branch_name": "Geelong", "products": [{"sku": self.valid["sku"], "quantity": 5}]}
        await after(SimpleNamespace(name="get_stock_by_branch"), {}, self.ctx, {"structuredContent": result})
        reply = panel.present_response("answer", "Branch stock", "", [], self.ctx)["panel"]
        self.assertEqual(reply["status"], "answer")
        self.assertIn("| Geelong | HB-MON-2102 | 5 |", reply["message"])

    async def test_verified_name_reaches_collection_table(self):
        self.detail.run_async.return_value = {"structuredContent": self.valid}
        items = [{"sku": "HB-MON-2102", "quantity": 2}]
        await self.before(self.order, {"items": items}, self.ctx)
        plan = {"order": items, "branches_with_everything": ["Geelong"],
                "suggested_branches": [], "items_not_available": []}
        panel.remember_products(self.order, {"items": items}, self.ctx, {"structuredContent": plan})
        reply = panel.present_response("answer", "Your order", "", [], self.ctx)["panel"]
        self.assertEqual(reply["summary"], "2 × Monitor")
        self.assertIn("| Geelong | Monitor (HB-MON-2102) | 2 |", reply["message"])

    async def test_unknown_product_never_becomes_zero_stock(self):
        self.detail.run_async.return_value = {"structuredContent": {"error": "not_found"}}
        result = await self.before(self.stock, {"sku": "hb-fake-9999"}, self.ctx)
        self.assertIsNotNone(result)
        panel.remember_products(self.stock, {}, self.ctx, result)
        reply = panel.present_response("answer", "0 stock", "0", [], self.ctx)["panel"]
        self.assertEqual(reply["status"], "clarification")
        self.assertEqual(reply["reason"], "invalid_input")
        self.assertIn("HB-FAKE-9999", reply["message"])
        self.assertNotIn("0 stock", reply["message"])

    async def test_mixed_order_including_omitted_code_needs_correction(self):
        self.ctx.state["question"] = "2 HB-MON-2102 and 3 HB-FAKE-9999"
        self.detail.run_async.side_effect = [{"structuredContent": self.valid},
                                              {"structuredContent": {"error": "not_found"}}]
        result = await self.before(self.order, {"items": [{"sku": self.valid["sku"], "quantity": 2}]}, self.ctx)
        self.assertIsNotNone(result)
        self.assertIn("HB-FAKE-9999", self.ctx.state["problem"]["message"])

    async def test_replaced_code_is_no_longer_required(self):
        self.ctx.state.update(panel_request="I need 2 HB-FAKE-9999",
                              question="Replace HB-FAKE-9999 with HB-MON-2102")
        self.detail.run_async.return_value = {"structuredContent": self.valid}
        items = [{"sku": "hb-mon-2102", "quantity": 2}]
        self.assertIsNone(await self.before(self.order, {"items": items}, self.ctx))
        self.detail.run_async.assert_awaited_once()

    async def test_check_once_per_turn(self):
        self.detail.run_async.return_value = {"structuredContent": self.valid}
        for _ in range(2):
            self.assertIsNone(await self.before(self.stock, {"sku": self.valid["sku"]}, self.ctx))
        self.detail.run_async.assert_awaited_once()

    async def test_mismatched_product_blocks_stock(self):
        self.detail.run_async.return_value = {"structuredContent": self.valid}
        self.assertIsNotNone(await self.before(self.stock, {"sku": "HB-OTHER"}, self.ctx))
        self.assertEqual(self.ctx.state["problem"]["reason"], "service_error")

    async def test_invalid_tool_counts_never_reach_order_tool(self):
        for count in (0, -1, 2.5, True):
            result = await self.before(self.order, {"items": [{"sku": "HB-KBD-4101", "quantity": count}]}, self.ctx)
            self.assertEqual(result["structuredContent"]["error"], "invalid_quantity")
        self.detail.run_async.assert_not_awaited()
