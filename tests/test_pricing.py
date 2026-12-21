import unittest
from decimal import Decimal

from pricing import check_price
from checker import PRODUCTS


class PriceTests(unittest.TestCase):
    def setUp(self):
        self.expected = Decimal(PRODUCTS["P2"]["mrp_inr"])

    def test_original_price_is_wrong(self):
        result = check_price(["Net Qty: 200 ml", "MRP Rs 499.00"], self.expected)
        self.assertEqual(result.status, "MRP_MISMATCH")
        self.assertEqual(result.observed, Decimal("499"))
        self.assertEqual(result.line, 1)

    def test_revision_and_alternate_currency_format(self):
        for price in ["MRP Rs 449.00", "₹449", "MRP: Rs.449"]:
            with self.subTest(price=price):
                self.assertEqual(check_price([price], self.expected).status, "MRP_MATCH")

    def test_missing_or_unreadable_is_uncertain(self):
        for text in ["Net Qty: 449 ml", "MRP Rs 44g", "MRP Rs 449.001", ""]:
            with self.subTest(text=text):
                self.assertEqual(check_price([text], self.expected).status, "MRP_NEEDS_REVIEW")

    def test_mismatch_on_second_panel(self):
        result = check_price(["₹449", "MRP Rs 449.01"], self.expected)
        self.assertEqual(result.status, "MRP_MISMATCH")
        self.assertEqual(result.line, 1)


if __name__ == "__main__":
    unittest.main()
