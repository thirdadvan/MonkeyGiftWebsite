import unittest
from backend.pancake.checkout_ui import consent_valid, render

class CheckoutUITests(unittest.TestCase):
    def test_each_policy_required_on_server(self):
        fields = dict(terms='1', privacy='1', ai_policy='1')
        self.assertTrue(consent_valid(fields))
        for key in fields:
            self.assertFalse(consent_valid({**fields, key:''}))

    def test_test_notice_separate_and_optional_coupon(self):
        html = render('<buyer@example.invalid>', 'en', lambda x:'<form>'+x+'</form>', lambda *args:'<button>'+args[1]+'</button>')
        self.assertEqual(html.count('type="checkbox"'), 3)
        self.assertNotIn('name="promo" required', html)
        self.assertIn('&lt;buyer@example.invalid&gt;', html)
        self.assertNotIn('test payment', html.split('<fieldset')[1].split('</fieldset>')[0].lower())
        self.assertIn('Save order & pay later', html)
        self.assertIn('No real charge', html)
