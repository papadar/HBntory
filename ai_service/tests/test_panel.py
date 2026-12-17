"""Panel contract checks; no database, model or Docker services required."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from google.genai import types
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.tools import FunctionTool

from ai_service.my_agent import panel


def order_result(items):
    return {'order': items, 'branches_with_everything': ['Geelong'],
            'suggested_branches': [], 'items_not_available': []}


LAPTOP_SEARCH = [
    {'sku': 'HB-LAP-1001', 'name': 'Holberton Student Laptop 14', 'category': 'Laptops'},
    {'sku': 'HB-LAP-1002', 'name': 'Holberton Student Laptop 16', 'category': 'Laptops'},
    {'sku': 'HB-BAG-1012', 'name': 'Laptop Backpack', 'category': 'Accessories'},
    {'sku': 'HB-PWR-8101', 'name': 'Laptop Charger 65W', 'category': 'Power'},
    {'sku': 'HB-BAG-1011', 'name': 'Laptop Sleeve 14', 'category': 'Accessories'},
]


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.context = SimpleNamespace(state={}, actions=SimpleNamespace(skip_summarization=False))
        self.product = {'sku': 'HB-LAP-1001', 'name': 'Student Laptop 14'}

    def remember(self, result, name='list_products'):
        panel.remember_products(SimpleNamespace(name=name), {}, self.context, result)

    def test_standalone_maths_cannot_be_published_as_an_answer(self):
        self.context.user_content = types.Content(parts=[types.Part(text='What is 7 times 8?')])
        panel.remember_request(self.context)
        self.remember({'panel': {'status': 'answer'}}, 'present_response')
        result = panel.present_response('answer', '56', '7 times 8 is 56', self.context)['panel']
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['reason'], 'unsupported')
        self.assertEqual(result['message'], panel.SCOPE_MESSAGE)
        self.assertEqual(result['summary'], '')

    def test_stock_calculations_are_allowed_only_for_the_current_turn(self):
        self.context.user_content = types.Content(parts=[types.Part(text='Combine the two branches.')])
        panel.remember_request(self.context)
        self.remember({'structuredContent': {'stock': [10, 4]}}, 'get_stock_by_product')
        total = panel.present_response('answer', '14 keyboards', '', self.context)['panel']
        self.assertEqual(total['message'], '14 keyboards')
        self.context.user_content = types.Content(parts=[types.Part(text='What is 2 + 2?')])
        panel.remember_request(self.context)
        reply = panel.present_response('answer', '4', '4', self.context)['panel']
        self.assertEqual(reply['message'], panel.SCOPE_MESSAGE)
        self.assertFalse(reply['summary'])

    def test_failed_stock_lookup_is_distinct_from_unrelated_request(self):
        self.remember({'isError': True}, 'get_stock_by_branch')
        result = panel.present_response('answer', '100 keyboards', '', self.context)['panel']
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['reason'], 'service_error')
        self.assertIn('try again', result['message'])
        self.assertNotIn('100', result['message'])

    def test_verified_branch_stock_overrides_incorrect_unavailable_status(self):
        question = 'whats in stock at gdeelong'
        self.context.user_content = types.Content(parts=[types.Part(text=question)])
        panel.remember_request(self.context)
        products = [{'sku': 'HB-KBD-4101', 'name': 'Mechanical Keyboard EN'},
                    {'sku': 'HB-MON-2102', 'name': '24 inch Compact Monitor'}]
        stock = {'branch_name': 'Geelong', 'products': [{'sku': p['sku'], 'quantity': 5} for p in products]}
        self.remember({'structuredContent': stock}, 'get_stock_by_branch')
        for product in products:
            self.remember({'structuredContent': product}, 'get_product')
        message = 'Stock at Geelong:\n\n| SKU | Quantity |\n| --- | --- |\n| HB-KBD-4101 | 5 |\n| HB-MON-2102 | 5 |'
        result = panel.present_response('unavailable', message, '2 products', self.context)['panel']
        self.assertEqual(result['status'], 'answer')
        self.assertNotIn('reason', result)
        self.assertEqual(result['summary'], question)
        for product in products:
            self.assertEqual(result['message'].count(product['sku']), 1)
            self.assertIn(f"| Geelong | {product['name']} ({product['sku']}) | 5 |", result['message'])

    def test_branch_discovery_alone_does_not_prove_stock(self):
        self.remember({'structuredContent': {'branches': [{'branch_name': 'Geelong'}]}}, 'list_branches')
        result = panel.present_response('unavailable', 'Stock is unavailable.', '', self.context)['panel']
        self.assertEqual(result['status'], 'unavailable')

    def test_plain_branch_listing_can_finish_without_another_model_call(self):
        for question, name in [('whats in stock at gdeelong', 'Geelong'),
                               ("What's in stock at the Melbourne CBD branch?", 'Melbourne CBD'),
                               ('What products are in stock in Geelong?', 'Geelong')]:
            with self.subTest(question=question):
                self.context.state = {'question': question, 'panel_request': question}
                self.assertIsNone(panel.present_problem(self.context, None))
                stock = {'branch_name': name, 'products': [{'sku': 'HB-MON-2102', 'quantity': 5}]}
                self.remember({'structuredContent': stock}, 'get_stock_by_branch')
                call = panel.present_problem(self.context, None).content.parts[0].function_call
                self.assertEqual(call.name, 'present_response')
                result = panel.present_response(**call.args, tool_context=self.context)['panel']
                self.assertEqual(result['status'], 'answer')
                self.assertTrue(result['message'].startswith('| Branch |'))
                self.assertIn(f'| {name} | HB-MON-2102 | 5 |', result['message'])

    def test_one_branch_does_not_finish_a_filter_comparison_or_correction(self):
        stock = {'branch_name': 'Geelong', 'products': [{'sku': 'HB-MON-2102', 'quantity': 5}]}
        self.remember({'structuredContent': stock}, 'get_stock_by_branch')
        for question in ['What products are available in Geelong under $100?',
                         'What is in stock at Geelong and Melbourne CBD?', 'How many units in Geelong?']:
            self.context.state.update(question=question, panel_request=question)
            self.assertIsNone(panel.present_problem(self.context, None))
            result = panel.present_response('answer', 'Comparison.', '', self.context)['panel']
            self.assertIn('Comparison.', result['message'])
        self.context.state.update(question='What is in stock at Geelong?', panel_request='I need 2 keyboards')
        self.assertIsNone(panel.present_problem(self.context, None))

    def test_empty_branch_is_a_verified_result_but_a_failed_lookup_is_not(self):
        stock = {'branch_name': 'Geelong', 'products': []}
        self.remember({'structuredContent': stock}, 'get_stock_by_branch')
        result = panel.present_response('unavailable', 'Cannot check.', '', self.context)['panel']
        self.assertEqual(result['status'], 'answer')
        self.assertEqual(result['message'], 'No stock recorded at Geelong.')

        self.remember({'structuredContent': {'error': 'timeout'}}, 'get_stock_by_branch')
        result = panel.present_response('unavailable', 'Cannot check.', '', self.context)['panel']
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['reason'], 'service_error')

    def test_verified_order_overrides_unavailable_but_keeps_clarification(self):
        order = order_result([{'sku': 'HB-KBD-4101', 'quantity': 2}])
        self.remember({'structuredContent': order}, 'find_branches_for_order')
        question = panel.present_response('clarification', 'How many monitors?', '', self.context)['panel']
        self.assertEqual(question['status'], 'clarification')
        result = panel.present_response('unavailable', 'Cannot check.', '', self.context)['panel']
        self.assertEqual(result['status'], 'answer')
        self.assertIn('| Geelong | HB-KBD-4101 | 2 |', result['message'])

    def test_later_product_lookup_cannot_hide_failed_stock_check(self):
        self.remember({'structuredContent': {'error': 'unavailable'}}, 'get_stock_by_product')
        self.remember({'structuredContent': self.product}, 'get_product')
        result = panel.present_response('answer', '42 laptops', '', self.context)['panel']
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('Branch stock', result['message'])
        self.context.user_content = types.Content(parts=[types.Part(text='Check again')])
        panel.remember_request(self.context)
        self.assertIsNone(panel.present_problem(self.context, None))

    def test_branch_suggestions_use_live_names_once(self):
        self.remember({'structuredContent': {'error': 'not_found'}}, 'get_stock_by_branch')
        retry = panel.present_problem(self.context, None)
        self.assertEqual(retry.content.parts[0].function_call.name, 'list_branches')
        self.remember({'structuredContent': {'branches': [{'branch_name': 'Geelong'}]}}, 'list_branches')
        call = panel.present_problem(self.context, None).content.parts[0].function_call
        self.assertEqual(call.name, 'present_response')
        self.assertIn('Geelong', call.args['message'])
        reply = panel.present_response(**call.args, tool_context=self.context)['panel']
        self.assertEqual(reply['reason'], 'invalid_input')

    def test_problem_reason_clears_on_follow_up(self):
        for question, reason in [('I need -5 monitors', 'invalid_input'), ('Reserve a monitor', 'unsupported')]:
            self.context.user_content = types.Content(parts=[types.Part(text=question)])
            panel.remember_request(self.context)
            call = panel.present_problem(self.context, None).content.parts[0].function_call
            result = panel.present_response(**call.args, tool_context=self.context)['panel']
            self.assertEqual(result['reason'], reason)
        self.context.user_content = types.Content(parts=[types.Part(text='I need 5 monitors')])
        panel.remember_request(self.context)
        result = panel.present_response('clarification', 'Which monitor?', '', self.context)['panel']
        self.assertNotIn('reason', result)

    def test_choices_use_catalog_names_and_deduplicate(self):
        self.remember({'structuredContent': {'products': [self.product]}})
        result = panel.present_response('clarification', 'Which laptop?', '6 laptops',
                                        self.context, choice_skus=['HB-LAP-1001', 'HB-LAP-1001'])
        self.assertEqual(result['panel']['choices'], [self.product])
        self.assertTrue(self.context.actions.skip_summarization)

    def test_unknown_choices_are_rejected_without_ending_turn(self):
        result = panel.present_response('clarification', 'Which laptop?', '6 laptops', self.context,
                                        choice_skus=['FAKE-SKU'])
        self.assertEqual(result['error'], 'unknown_choices')
        self.assertFalse(self.context.actions.skip_summarization)

    def test_keyboard_selection_mislabeled_as_answer_still_has_buttons(self):
        keyboards = [
            {'sku': 'HB-KBD-4101', 'name': 'Mechanical Keyboard EN'},
            {'sku': 'HB-KBD-4102', 'name': 'Compact Keyboard ES'},
        ]
        self.remember({'structuredContent': {'products': keyboards}})
        message = ('I found 2 keyboards in our catalog:\n\n'
                   '- **HB-KBD-4101** - Mechanical Keyboard EN - $74.00\n'
                   '- **HB-KBD-4102** - Compact Keyboard ES - $49.99\n\n'
                   'Which keyboard would you like to order?')
        result = panel.present_response('answer', message, 'Order a keyboard', self.context)['panel']
        self.assertEqual(result['status'], 'clarification')
        self.assertEqual(result['choices'], keyboards)
        prompt = message.replace('to order?', 'to order and in what quantity?')
        result = panel.present_response('answer', prompt, '', self.context)['panel']
        self.assertEqual(result['status'], 'clarification')
        self.assertEqual(result['choices'], keyboards)

    def test_order_for_a_generic_product_must_wait_for_the_users_choice(self):
        keyboards = [{'sku': 'HB-KBD-4101', 'name': 'Mechanical Keyboard EN'},
                     {'sku': 'HB-KBD-4102', 'name': 'Compact Keyboard ES'}]
        items = [{'sku': 'HB-KBD-4101', 'quantity': 2}]
        for question, expected in [('I need 2 keyboards. Which branches can supply them?', 'clarification'),
                                   ('HB-KBD-4101', 'answer'), ('I need 2 mechanical keyboards.', 'answer')]:
            with self.subTest(question=question):
                self.context.user_content = types.Content(parts=[types.Part(text=question)])
                panel.remember_request(self.context)
                panel.remember_products(SimpleNamespace(name='list_products'), {'search': 'keyboard'},
                                        self.context, {'structuredContent': {'products': keyboards}})
                if expected == 'clarification':
                    self.remember({'structuredContent': {'stock': [10, 4]}}, 'get_stock_by_product')
                    stock = panel.present_response('answer', '14 in stock.', '', self.context)['panel']
                    self.assertEqual(stock['status'], 'clarification')
                    self.assertEqual(stock['choices'], keyboards)
                self.remember({'structuredContent': order_result(items)}, 'find_branches_for_order')
                result = panel.present_response('answer', 'Collect these.', '', self.context)['panel']
                self.assertEqual(result['status'], expected)
                if expected == 'clarification':
                    self.assertEqual(result['choices'], keyboards)
                    self.assertEqual(result['message'], 'Which model would you like?')
                    result = panel.present_response('clarification', 'Both in stock. Which keyboard?',
                                                    'Both in stock.', self.context,
                                                    choice_skus=['HB-KBD-4101', 'HB-KBD-4102'])['panel']
                    self.assertEqual(result['message'], 'Which model would you like?')
                    self.assertEqual(result['summary'], question)
                else:
                    self.assertEqual(result['summary'], '2 × Mechanical Keyboard EN')

    def test_laptop_order_asks_only_for_laptop_models_before_checking_stock(self):
        question = 'Where can I buy 6 laptops'
        self.context.user_content = types.Content(parts=[types.Part(text=question)])
        panel.remember_request(self.context)
        panel.remember_products(SimpleNamespace(name='list_products'), {'search': 'laptop'},
                                self.context, {'structuredContent': {'products': LAPTOP_SEARCH}})
        call = panel.present_problem(self.context, None).content.parts[0].function_call
        self.assertEqual(call.name, 'present_response')
        reply = panel.present_response(**call.args, tool_context=self.context)['panel']
        self.assertEqual(reply['status'], 'clarification')
        self.assertEqual(reply['summary'], question)
        self.assertEqual([p['sku'] for p in reply['choices']], ['HB-LAP-1001', 'HB-LAP-1002'])

        # Stale choices from the model must not put accessories back in the panel.
        mixed = panel.present_response('clarification', 'Laptop or backpack?', '',
                                       self.context, choice_skus=[p['sku'] for p in LAPTOP_SEARCH])['panel']
        self.assertEqual(mixed, reply)

        self.context.user_content = types.Content(parts=[types.Part(text='HB-LAP-1002')])
        panel.remember_request(self.context)
        self.assertIsNone(panel.present_problem(self.context, None))
        self.assertEqual(self.context.state['panel_request'], question)
        self.remember({'structuredContent': LAPTOP_SEARCH[1]}, 'get_product')
        items = [{'sku': 'HB-LAP-1002', 'quantity': 6}]
        self.remember({'structuredContent': order_result(items)}, 'find_branches_for_order')
        plan = panel.present_response('answer', 'Your order.', '', self.context)['panel']
        self.assertEqual(plan['summary'], '6 × Holberton Student Laptop 16')

    def test_laptop_as_a_modifier_does_not_force_a_laptop_selection(self):
        for question in ('I need 2 laptop chargers', 'Where can I buy a laptop sleeve?',
                         'Show me laptop accessories', 'I need 3 laptop backpacks'):
            with self.subTest(question=question):
                self.context.user_content = types.Content(parts=[types.Part(text=question)])
                panel.remember_request(self.context)
                panel.remember_products(SimpleNamespace(name='list_products'), {'search': 'laptop'},
                                        self.context, {'structuredContent': {'products': LAPTOP_SEARCH}})
                self.assertEqual(self.context.state['order_choices'], [])
                self.assertEqual(self.context.state['catalog_matches'], LAPTOP_SEARCH)

    def test_charger_stock_lookup_does_not_list_unrelated_branch_inventory(self):
        self.context.state['question'] = 'Where can I buy 2 laptop chargers?'
        charger = LAPTOP_SEARCH[3]
        panel.remember_products(SimpleNamespace(name='list_products'), {'search': 'laptop charger'},
                                self.context, {'structuredContent': {'products': [charger]}})
        self.remember({'structuredContent': {'sku': charger['sku'], 'branches': []}}, 'get_stock_by_product')
        self.remember({'structuredContent': {'branch_name': 'Geelong', 'products': [
            {'sku': 'HB-LAP-1001', 'quantity': 8}, {'sku': 'HB-KBD-4101', 'quantity': 5},
        ]}}, 'get_stock_by_branch')
        result = panel.present_response('answer', 'No chargers.', '', self.context)['panel']
        self.assertIn('Laptop Charger 65W', result['message'])
        self.assertNotIn('HB-LAP', result['message'])
        self.assertNotIn('HB-KBD', result['message'])

    def test_selection_only_offers_mentioned_catalog_products(self):
        products = [self.product, {'sku': 'HB-LAP-1002', 'name': 'Student Laptop 16'},
                    {'sku': 'HB-KBD-4101', 'name': 'Mechanical Keyboard EN'}]
        self.remember({'structuredContent': {'products': products}})
        result = panel.present_response('clarification',
                                        'Choose one model: Student Laptop 14 or Student Laptop 16.',
                                        '6 laptops', self.context)['panel']
        self.assertEqual([item['sku'] for item in result['choices']], ['HB-LAP-1001', 'HB-LAP-1002'])

    def test_preference_question_repairs_missing_or_stale_choices(self):
        keyboards = [{'sku': 'HB-KBD-4101', 'name': 'Mechanical Keyboard EN'},
                     {'sku': 'HB-KBD-4102', 'name': 'Compact Keyboard ES'}]
        self.remember({'structuredContent': {'products': [self.product, *keyboards]}})
        message = 'Would you prefer HB-KBD-4101 or HB-KBD-4102?'
        for status, skus in [('answer', []), ('clarification', ['HB-LAP-1001']),
                             ('clarification', ['HB-KBD-4101'])]:
            with self.subTest(status=status, skus=skus):
                result = panel.present_response(status, message, '', self.context, choice_skus=skus)['panel']
                self.assertEqual(result['status'], 'clarification')
                self.assertEqual(result['choices'], keyboards)

    def test_branch_choice_does_not_replace_a_complete_order(self):
        keyboard = {'sku': 'HB-KBD-4101', 'name': 'Mechanical Keyboard EN'}
        items = [{'sku': 'HB-LAP-1001', 'quantity': 1}, {'sku': 'HB-KBD-4101', 'quantity': 2}]
        self.remember({'structuredContent': {'products': [self.product, keyboard]}})
        self.remember({'structuredContent': order_result(items)}, 'find_branches_for_order')
        for message in ['Choose one of these branches for HB-LAP-1001 and HB-KBD-4101.',
                        'You can pick up HB-LAP-1001 and HB-KBD-4101 in Geelong.']:
            with self.subTest(message=message):
                result = panel.present_response('answer', message, '', self.context)['panel']
                self.assertEqual(result['status'], 'answer')
                self.assertEqual(result['choices'], [])
                self.assertIn('| Geelong | Student Laptop 14 (HB-LAP-1001) | 1 |', result['message'])
                self.assertIn('| Geelong | Mechanical Keyboard EN (HB-KBD-4101) | 2 |', result['message'])

    def test_previous_selection_does_not_appear_as_a_keyboard_choice(self):
        keyboards = [{'sku': 'HB-KBD-4101', 'name': 'Mechanical Keyboard EN'},
                     {'sku': 'HB-KBD-4102', 'name': 'Compact Keyboard ES'}]
        self.remember({'structuredContent': {'products': [self.product, *keyboards]}})
        message = 'You selected HB-LAP-1001. Would you prefer HB-KBD-4101 or HB-KBD-4102?'
        for choices in [[], ['HB-KBD-4101', 'HB-KBD-4102']]:
            result = panel.present_response('clarification', message, '', self.context, choice_skus=choices)['panel']
            self.assertEqual(result['choices'], keyboards)

    def test_catalog_listing_and_missing_quantity_do_not_show_product_buttons(self):
        self.remember({'structuredContent': {'products': [self.product, {'sku': 'HB-LAP-1002', 'name': 'Student Laptop 16'}]}})
        result = panel.present_response('answer', 'HB-LAP-1001 is a Student Laptop 14.', '', self.context)['panel']
        self.assertEqual(result['status'], 'answer')
        self.assertEqual(result['choices'], [])
        result = panel.present_response('clarification', 'How many HB-LAP-1001 units do you need?', '', self.context)['panel']
        self.assertEqual(result['choices'], [])
        result = panel.present_response('clarification', 'For HB-LAP-1001 and HB-LAP-1002, which branch would you like to check?', '', self.context)['panel']
        self.assertEqual(result['choices'], [])

    def test_mcp_text_results_and_product_detail_are_supported(self):
        self.remember({'content': [{'type': 'text', 'text': json.dumps(self.product)}]}, 'get_product')
        self.assertEqual(self.context.state['panel_products']['HB-LAP-1001'], self.product)

    def test_detail_fields_are_in_answer_and_summary_is_request(self):
        question = 'Give me details about HB-LAP-1001'
        self.context.state["panel_request"] = question
        self.remember({'structuredContent': dict(self.product, unit_price=1299, currency='USD',
                                                 weight_kg=2.1, brand='Campus')}, 'get_product')
        result = panel.present_response('answer', 'Details retrieved.', 'Wrong price', self.context)['panel']
        self.assertEqual(result['summary'], question)
        for fact in ('Student Laptop 14', 'HB-LAP-1001', '1,299.00 USD', '2.1 kg', 'Campus'):
            self.assertIn(fact, result['message'])

    def test_stock_totals_and_names_survive_formatting(self):
        self.remember({'structuredContent': self.product}, 'get_product')
        self.remember({'structuredContent': {'sku': 'HB-LAP-1001', 'total_quantity': 5,
                                             'branches': [{'branch_name': 'Geelong', 'quantity': 5}]}},
                      'get_stock_by_product')
        result = panel.present_response('answer', '5 in total.', '', self.context)['panel']
        self.assertIn('5 in total.', result['message'])
        self.assertIn('| Geelong | Student Laptop 14 (HB-LAP-1001) | 5 |', result['message'])

    def test_shortage_labels_include_names_without_changing_shortfall(self):
        plan = {'order': [{'sku': 'HB-LAP-1001', 'quantity': 4}], 'branches_with_everything': [],
                'suggested_branches': [], 'items_not_available': [
                    {'sku': 'HB-LAP-1001', 'wanted': 4, 'total_available': 1}]}
        text, summary = panel.format_order(plan, {'HB-LAP-1001': 'Student Laptop 14'})
        self.assertEqual(summary, '4 × Student Laptop 14')
        self.assertIn('| Student Laptop 14 (HB-LAP-1001) | 4 | 1 | 3 |', text)

    def test_order_summary_falls_back_to_sku_for_unlabelled_lines(self):
        plan = order_result([{'sku': 'HB-MON-2102', 'quantity': 7}, {'sku': 'HB-LAP-1001', 'quantity': 4}])
        text, summary = panel.format_order(plan, {'HB-MON-2102': '24 inch Compact Monitor'})
        self.assertEqual(summary, '7 × 24 inch Compact Monitor, 4 × HB-LAP-1001')
        self.assertIn('24 inch Compact Monitor (HB-MON-2102)', text)

    def test_lookup_errors_do_not_add_choices(self):
        self.remember({'structuredContent': {'error': 'unavailable'}})
        self.remember({'content': [{'type': 'text', 'text': 'not JSON'}]})
        self.assertNotIn('panel_products', self.context.state)
        self.assertEqual(self.context.state['lookup'], 'failed')

    def test_final_responses_ignore_stray_choices_without_retrying(self):
        self.remember({'structuredContent': {'products': [self.product]}})
        for status in ('answer', 'unavailable'):
            for skus in (None, [], [self.product['sku']], ['FAKE']):
                with self.subTest(status=status, skus=skus):
                    self.context.actions.skip_summarization = False
                    result = panel.present_response(status, 'Response', '', self.context, choice_skus=skus)
                    self.assertEqual(result['panel']['status'], status)
                    self.assertEqual(result['panel']['choices'], [])
                    self.assertTrue(self.context.actions.skip_summarization)

    def test_free_text_clarification_and_unavailable_are_explicit(self):
        for status in ('clarification', 'unavailable'):
            with self.subTest(status=status):
                result = panel.present_response(status, 'Please specify a branch.' if status == 'clarification' else 'Stock is unavailable.', '', self.context)
                self.assertEqual(result['panel']['status'], status)

    def test_empty_or_invalid_presentation_is_rejected(self):
        self.assertIn('error', panel.present_response('answer', ' ', '', self.context))
        self.assertIn('error', panel.present_response('unknown', 'Hello', '', self.context))

    def test_order_plan_replaces_incorrect_model_quantities(self):
        order = {
            'order': [{'sku': 'HB-LAP-1001', 'quantity': 6}],
            'branches_with_everything': [],
            'suggested_branches': [
                {'branch_name': 'Melbourne CBD', 'items': [{'sku': 'HB-LAP-1001', 'quantity': 5}]},
                {'branch_name': 'Geelong', 'items': [{'sku': 'HB-LAP-1001', 'quantity': 1}]},
            ],
            'items_not_available': [],
        }
        self.remember({'structuredContent': order}, 'find_branches_for_order')
        result = panel.present_response('answer', 'Ballarat has 8 laptops.', 'wrong summary', self.context)['panel']
        self.assertNotIn('Ballarat', result['message'])
        self.assertIn('| Melbourne CBD | HB-LAP-1001 | 5 |', result['message'])
        self.assertIn('| Geelong | HB-LAP-1001 | 1 |', result['message'])
        self.assertEqual(result['summary'], '6 × HB-LAP-1001')

    def test_order_shortfall_and_single_branch_alternatives(self):
        order = {'order': [{'sku': 'HB-LAP-1001', 'quantity': 50}], 'branches_with_everything': [], 'suggested_branches': [],
                 'items_not_available': [{'sku': 'HB-LAP-1001', 'wanted': 50, 'total_available': 7}]}
        message, _ = panel.format_order(order)
        self.assertIn('| HB-LAP-1001 | 50 | 7 | 43 |', message)
        order.update(order=[{'sku': 'HB-LAP-1001', 'quantity': 1}], branches_with_everything=['Melbourne CBD', 'Geelong'], items_not_available=[])
        message, _ = panel.format_order(order)
        self.assertIn('Choose **one**', message)
        self.assertIn('| Geelong | HB-LAP-1001 | 1 |', message)


class FallbackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.context = SimpleNamespace(state={}, actions=SimpleNamespace(skip_summarization=False),
                                       user_content=types.Content(parts=[types.Part(text='My order')]))
        self.items = [{'sku': 'HB-LAP-1001', 'quantity': 1}, {'sku': 'HB-KBD-4101', 'quantity': 2}]
        self.callback = panel.panel_fallback(None)

    def lookup(self, items, result=None):
        panel.remember_products(SimpleNamespace(name='find_branches_for_order'), {'items': items},
                                self.context, {'structuredContent': result or order_result(items)})

    async def test_adk_can_present_an_order_without_choice_skus(self):
        tool = FunctionTool(panel.present_response)
        request = LlmRequest()
        request.append_tools([tool])
        schema = request.config.tools[0].function_declarations[0].parameters_json_schema
        self.assertEqual(set(schema['required']), {'status', 'message', 'summary'})
        self.assertEqual(set(schema['properties']), {'status', 'message', 'summary', 'choice_skus'})

        self.lookup(self.items)
        result = await tool.run_async(
            args={'status': 'answer', 'message': 'Collect your order.', 'summary': 'Order'},
            tool_context=self.context,
        )
        self.assertEqual(result['panel']['status'], 'answer')
        self.assertEqual(result['panel']['choices'], [])
        self.assertIn('| Geelong | HB-LAP-1001 | 1 |', result['panel']['message'])
        self.assertTrue(self.context.actions.skip_summarization)

    async def test_stock_question_filters_both_model_input_and_catalog_table(self):
        self.context.user_content = types.Content(parts=[types.Part(text='Which laptops are in stock?')])
        panel.remember_request(self.context)
        data = {'count': len(LAPTOP_SEARCH), 'products': LAPTOP_SEARCH}
        response = {'content': [{'type': 'text', 'text': json.dumps(data)}], 'structuredContent': data}
        result = await panel.record_results(None)(SimpleNamespace(name='list_products'),
                                                 {'search': 'Laptop'}, self.context, response)
        self.assertEqual(panel._tool_data(result), {'count': 2, 'products': LAPTOP_SEARCH[:2]})
        self.assertNotIn('Backpack', json.dumps(result))
        self.assertEqual(self.context.state['catalog_matches'], LAPTOP_SEARCH[:2])
        self.assertEqual(self.context.state['order_choices'], [])

    async def test_branch_first_lookup_filters_only_when_a_category_was_requested(self):
        listing = SimpleNamespace(name='list_products', run_async=AsyncMock(
            return_value={'structuredContent': {'products': LAPTOP_SEARCH}}))
        callback = panel.record_results(SimpleNamespace(get_tools=AsyncMock(return_value=[listing])))
        stock = {'branch_name': 'Geelong', 'products': [{'sku': p['sku'], 'quantity': 4} for p in LAPTOP_SEARCH]}
        for question, expected in [('Which laptops are in stock at Geelong?', LAPTOP_SEARCH[:2]),
                                   ('What is in stock at Geelong?', LAPTOP_SEARCH)]:
            with self.subTest(question=question):
                self.context.state = {}
                self.context.user_content = types.Content(parts=[types.Part(text=question)])
                panel.remember_request(self.context)
                await callback(SimpleNamespace(name='get_stock_by_branch'), {}, self.context,
                               {'structuredContent': stock})
                result = panel.present_response('answer', 'In stock.', '', self.context)['panel']
                for product in LAPTOP_SEARCH:
                    self.assertEqual(product['sku'] in result['message'], product in expected)

    async def test_plain_unrelated_answer_is_redirected_without_a_second_model_call(self):
        self.context.user_content = types.Content(parts=[types.Part(text='What is 7 times 8?')])
        panel.remember_request(self.context)
        reply = LlmResponse(content=types.Content(parts=[types.Part(text='56')]))
        response = await self.callback(self.context, reply)
        args = response.content.parts[0].function_call.args
        self.assertEqual(args['message'], panel.SCOPE_MESSAGE)
        self.assertEqual(args['status'], 'unavailable')

    async def test_separate_lookups_trigger_one_combined_check_before_presenting(self):
        self.lookup(self.items[:1])
        self.lookup(self.items[:1])
        self.lookup(self.items[1:])
        answer = types.FunctionCall(name='present_response', args={'status': 'answer'})
        reply = LlmResponse(content=types.Content(parts=[types.Part(function_call=answer)]))
        retry = await self.callback(self.context, reply)
        call = retry.content.parts[0].function_call
        self.assertEqual(call.name, 'find_branches_for_order')
        self.assertEqual(call.args['items'], self.items)
        self.lookup(call.args['items'])
        self.assertIsNone(await self.callback(self.context, reply))
        result = panel.present_response('answer', 'Order ready.', '', self.context)['panel']
        self.assertEqual(result['summary'], '1 × HB-LAP-1001, 2 × HB-KBD-4101')

    async def test_failed_recheck_cannot_publish_a_partial_order_or_retry_forever(self):
        self.lookup(self.items[:1])
        self.lookup(self.items[1:])
        reply = LlmResponse(content=types.Content(parts=[types.Part(text='Only keyboards.')]))
        retry = await self.callback(self.context, reply)
        self.assertEqual(retry.content.parts[0].function_call.name, 'find_branches_for_order')
        self.lookup(self.items, {'error': 'unavailable'})
        response = await self.callback(self.context, reply)
        call = response.content.parts[0].function_call
        self.assertEqual(call.name, 'present_response')
        result = panel.present_response(**call.args, tool_context=self.context)['panel']
        self.assertEqual(result['status'], 'unavailable')
        self.assertNotIn('Only keyboards', result['message'])

    async def test_plain_order_uses_tool_result_without_classification_and_corrections_start_fresh(self):
        self.lookup(self.items)
        reply = LlmResponse(content=types.Content(parts=[types.Part(text='Wrong quantities.')]))
        response = await self.callback(self.context, reply)
        call = response.content.parts[0].function_call
        result = panel.present_response(**call.args, tool_context=self.context)['panel']
        self.assertEqual(result['summary'], '1 × HB-LAP-1001, 2 × HB-KBD-4101')
        panel.remember_request(self.context)
        self.lookup(self.items[1:])
        result = panel.present_response('answer', 'Just keyboards.', '', self.context)['panel']
        self.assertEqual(result['summary'], '2 × HB-KBD-4101')

    async def test_incomplete_result_is_not_presented_as_the_requested_order(self):
        empty = dict(order_result(self.items), branches_with_everything=[])
        partial = dict(empty, suggested_branches=[{'branch_name': 'Geelong', 'items': self.items[:1]}])
        for order in [order_result(self.items[1:]), empty, partial]:
            with self.subTest(order=order):
                self.lookup(self.items, order)
                result = panel.present_response('answer', 'Everything is available.', '', self.context)['panel']
                self.assertEqual(result['status'], 'unavailable')
                self.assertEqual(result['reason'], 'service_error')
                self.assertEqual(result['summary'], '')

        partial['items_not_available'] = [{'sku': 'HB-KBD-4101', 'wanted': 2, 'total_available': 1}]
        self.lookup(self.items, partial)
        result = panel.present_response('answer', 'Available lines.', '', self.context)['panel']
        self.assertEqual(result['status'], 'answer')
        self.assertIn('| HB-KBD-4101 | 2 | 1 | 1 |', result['message'])

    async def test_earlier_lookup_does_not_swallow_a_quantity_question(self):
        class Model:
            async def generate_content_async(self, request, stream):
                choice = {'status': 'clarification', 'summary': 'Laptop and keyboards'}
                yield LlmResponse(content=types.Content(parts=[types.Part(text=json.dumps(choice))]))

        self.lookup(self.items[:1])
        question = 'How many keyboards do you need?'
        reply = LlmResponse(content=types.Content(parts=[types.Part(text=question)]))
        response = await panel.panel_fallback(Model())(self.context, reply)
        args = response.content.parts[0].function_call.args
        result = panel.present_response(**args, tool_context=self.context)['panel']
        self.assertEqual(result['status'], 'clarification')
        self.assertEqual(result['message'], question)
        self.assertEqual(result['choices'], [])

    async def test_thought_only_completion_still_presents_successful_order(self):
        callback = panel.panel_fallback(None)
        context = SimpleNamespace(state={'panel_order': {'order': [{'sku': 'HB-KBD-4101', 'quantity': 2}]}})
        response = await callback(context, LlmResponse(
            content=types.Content(parts=[types.Part(text='I should present the tool result.', thought=True)]),
            error_code='MODEL_RETURNED_NO_CONTENT',
        ))
        call = response.content.parts[0].function_call
        self.assertEqual(call.name, 'present_response')
        self.assertEqual(call.args['status'], 'answer')
        self.assertIsNone(response.error_code)

    async def test_final_text_becomes_validated_presentation_without_rewriting_facts(self):
        class Model:
            async def generate_content_async(self, request, stream):
                self.request = request
                yield LlmResponse(content=types.Content(parts=[types.Part(text=json.dumps({
                    'status': 'clarification', 'summary': '6 laptops',
                    'choice_skus': ['HB-LAP-1001', 'INVENTED'],
                }))]))
        context = SimpleNamespace(state={'panel_products': {'HB-LAP-1001': {'sku': 'HB-LAP-1001', 'name': 'Laptop'}}},
                                  user_content=types.Content(parts=[types.Part(text='6 laptops')]))
        panel.remember_request(context)
        model = Model()
        callback = panel.panel_fallback(model)
        response = await callback(context, LlmResponse(content=types.Content(parts=[types.Part(text='Which laptop model?')])))
        args = response.content.parts[0].function_call.args
        self.assertEqual(args['message'], 'Which laptop model?')
        self.assertEqual(args['choice_skus'], ['HB-LAP-1001'])
        self.assertEqual(context.state['panel_request'], '6 laptops')
        context.user_content = types.Content(parts=[types.Part(text='HB-LAP-1001')])
        panel.remember_request(context)
        self.assertEqual(context.state['panel_request'], '6 laptops')
        self.assertIsNone(context.state['panel_order'])

    async def test_partial_text_and_tool_calls_do_not_trigger_an_extra_model_call(self):
        callback = panel.panel_fallback(None)
        self.assertIsNone(await callback(None, LlmResponse(partial=True, content=types.Content(parts=[types.Part(text='Wait')]))))
        self.assertIsNone(await callback(None, LlmResponse(content=types.Content(parts=[types.Part(function_call=types.FunctionCall(name='list_products', args={}))]))))


if __name__ == '__main__':
    unittest.main()
