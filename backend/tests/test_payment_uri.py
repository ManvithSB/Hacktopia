import math
import unittest

from backend.engine.payment_uri import parse_payment_uri
from backend.engine.risk_aggregation import _payment_finding
from backend.schemas import CoverageStatus


class TestPaymentUriAmounts(unittest.TestCase):
    def test_non_positive_and_non_finite_amounts_are_rejected(self):
        for amount in ("NaN", "inf", "-inf", "0", "-1"):
            with self.subTest(amount=amount):
                result = parse_payment_uri(
                    f"upi://pay?pa=merchant%40example&am={amount}"
                )

                self.assertEqual(result["status"], "suspicious")
                self.assertEqual(
                    result["signals"],
                    ["payment_uri_invalid_amount"],
                )

    def test_positive_amount_remains_valid(self):
        result = parse_payment_uri(
            "upi://pay?pa=merchant%40example&am=125.50&pn=Merchant"
        )

        self.assertEqual(result["status"], "inspected")
        self.assertEqual(result["amount"], 125.5)
        self.assertEqual(result["upi_id"], "merchant@example")
        self.assertEqual(result["payee"], "Merchant")
        self.assertEqual(result["signals"], [])

    def test_payment_finding_rejects_non_finite_amounts(self):
        for amount in (math.nan, math.inf, -math.inf):
            with self.subTest(amount=amount):
                with self.assertRaisesRegex(ValueError, "must be finite"):
                    _payment_finding(
                        {"status": "inspected", "amount": amount},
                        source="upi_uri",
                        payment_coverage=CoverageStatus.ANALYZED,
                    )


if __name__ == "__main__":
    unittest.main()