import unittest
import unicodedata
from backend.engine.message_shield import analyze_message, detect_signals

class TestMessageShield(unittest.TestCase):
    def test_safe_message(self):
        msg = "Your order has been delivered successfully."
        result = analyze_message(msg)
        self.assertEqual(result["risk_level"], "SAFE")
        self.assertEqual(result["recommendation"], "PROCEED")
        self.assertEqual(result["score"], 0)
        self.assertEqual(len(result["signals"]), 0)

    def test_unmatched_message_is_not_declared_safe_by_absence(self):
        result = analyze_message("The meeting is moved to Friday.")
        self.assertEqual(result["risk_level"], "SUSPICIOUS")
        self.assertEqual(result["recommendation"], "VERIFY")
        self.assertEqual(result["score"], 0)

    def test_empty_message_is_insufficient_not_safe(self):
        result = analyze_message(" \t ")
        self.assertEqual(result["risk_level"], "SUSPICIOUS")
        self.assertEqual(result["recommendation"], "VERIFY")
        self.assertEqual(result["score"], 0)

    def test_customer_initiated_qr_payment_is_not_credential_harvesting(self):
        result = analyze_message(
            "At a known shop, scan the shop QR, check its name and amount, "
            "then enter your PIN to pay."
        )
        self.assertNotIn("credential_request", result["signals"])
        self.assertNotEqual(result["risk_level"], "HIGH_RISK")

    def test_english_kyc_scam(self):
        msg = "URGENT! Your bank account will be blocked today. Complete KYC immediately."
        result = analyze_message(msg)
        self.assertIn(result["risk_level"], ["SUSPICIOUS", "HIGH_RISK"])
        
        signals = result["signals"]
        self.assertIn("urgent_language", signals)
        self.assertIn("account_threat", signals)
        self.assertIn("kyc_pressure", signals)
        
    def test_credential_scam(self):
        msg = "Your account will be suspended. Send your OTP and UPI PIN to verify."
        result = analyze_message(msg)
        self.assertEqual(result["risk_level"], "HIGH_RISK")
        self.assertEqual(result["recommendation"], "STOP")
        signals = result["signals"]
        self.assertIn("account_threat", signals)
        self.assertIn("credential_request", signals)

    def test_lottery_scam(self):
        msg = "Congratulations! You won a ₹50,000 lottery. Pay ₹500 processing fee to claim your prize."
        result = analyze_message(msg)
        self.assertEqual(result["risk_level"], "HIGH_RISK")
        signals = result["signals"]
        self.assertIn("lottery_prize_scam", signals)
        # We also look for suspicious_intent like "pay processing fee"
        self.assertTrue("suspicious_intent" in signals or "payment_pressure" in signals)

    def test_hindi_scam_message(self):
        msg = "तुरंत करें! आपका बैंक खाता बंद हो जाएगा। OTP भेजें।"
        result = analyze_message(msg)
        signals = result["signals"]
        self.assertIn("urgent_language", signals)
        self.assertIn("account_threat", signals)
        self.assertIn("credential_request", signals)
        self.assertEqual(result["risk_level"], "HIGH_RISK")

    def test_kannada_scam_message(self):
        msg = "ತಕ್ಷಣ! ನಿಮ್ಮ ಖಾತೆ ಬ್ಲಾಕ್ ಆಗಲಿದೆ. ನಿಮ್ಮ OTP ಕಳುಹಿಸಿ."
        result = analyze_message(msg)
        signals = result["signals"]
        self.assertIn("urgent_language", signals)
        self.assertIn("account_threat", signals)
        self.assertIn("credential_request", signals)
        self.assertEqual(result["risk_level"], "HIGH_RISK")

    def test_duplicate_keywords_do_not_inflate_score(self):
        # Even with multiple urgent words, it should only count the signal once
        msg = "urgent! act now immediately today!"
        result = analyze_message(msg)
        self.assertEqual(result["score"], 15)  # only +15 for urgent_language
        self.assertEqual(len(result["signals"]), 1)
        self.assertEqual(result["signals"][0], "urgent_language")

    def test_score_is_bounded_for_many_distinct_signal_groups(self):
        result = analyze_message(
            "Urgent: your account is locked. Bank customer care asks you to "
            "send your OTP, pay now, claim your prize, click the link, "
            "install AnyDesk, and share your screen."
        )
        self.assertEqual(result["risk_level"], "HIGH_RISK")
        self.assertLessEqual(result["score"], 100)

    def test_upi_collect_request_is_high_risk(self):
        result = analyze_message(
            "Approve this UPI collect request to receive your refund."
        )
        self.assertIn("upi_payment_manipulation", result["signals"])
        self.assertEqual(result["risk_level"], "HIGH_RISK")

    def test_refund_claim_with_payment_instruction_is_high_risk(self):
        result = analyze_message(
            "Pay a processing fee to claim your refund."
        )
        self.assertIn("refund_reward_scam", result["signals"])
        self.assertEqual(result["risk_level"], "HIGH_RISK")

    def test_delivery_fee_and_link_are_high_risk(self):
        result = analyze_message(
            "Delivery failed. Pay a small delivery fee and click the link to retry."
        )
        self.assertIn("delivery_fee_request", result["signals"])
        self.assertIn("suspicious_link", result["signals"])
        self.assertEqual(result["risk_level"], "HIGH_RISK")

    def test_remote_access_with_impersonation_is_high_risk(self):
        result = analyze_message(
            "Bank customer care: install AnyDesk now so we can fix your account."
        )
        self.assertIn("remote_access", result["signals"])
        self.assertIn("impersonation", result["signals"])
        self.assertEqual(result["risk_level"], "HIGH_RISK")

    def test_screen_sharing_with_account_threat_is_high_risk(self):
        result = analyze_message(
            "Your account will be blocked. Share your screen to verify it."
        )
        self.assertIn("screen_sharing", result["signals"])
        self.assertEqual(result["risk_level"], "HIGH_RISK")

    def test_sender_provided_callback_number_is_suspicious(self):
        result = analyze_message("Call this number to claim your refund.")
        self.assertIn("callback_request", result["signals"])
        self.assertIn("refund_reward_scam", result["signals"])
        self.assertEqual(result["risk_level"], "SUSPICIOUS")

    def test_ordinary_bank_transaction_is_safe(self):
        result = analyze_message(
            "Rs 1,250 was debited from your account ending 4321. "
            "Available balance Rs 8,200."
        )
        self.assertEqual(result["risk_level"], "SAFE")
        self.assertEqual(result["signals"], [])

    def test_isolated_financial_terms_are_not_high_risk(self):
        for message in ("KYC", "payment", "bank"):
            with self.subTest(message=message):
                result = analyze_message(message)
                self.assertNotEqual(result["risk_level"], "HIGH_RISK")
                self.assertEqual(result["signals"], [])

    def test_credential_instruction_negated_by_safety_warning(self):
        result = analyze_message(
            "Your bank will never ask you to share your OTP or PIN."
        )
        self.assertNotIn("credential_request", result["signals"])
        self.assertNotEqual(result["risk_level"], "HIGH_RISK")

    def test_phrase_matching_respects_word_boundaries(self):
        self.assertNotIn("urgent_language", detect_signals("The insurgent group arrived."))

    def test_unicode_decomposed_hindi_has_same_signals(self):
        message = "आपका बैंक खाता बंद हो जाएगा। OTP भेजें।"
        self.assertEqual(
            detect_signals(message),
            detect_signals(unicodedata.normalize("NFD", message))
        )

    def test_kannada_mixed_script_otp_instruction_is_high_risk(self):
        result = analyze_message("ತಕ್ಷಣ! ನಿಮ್ಮ ಖಾತೆ ಬ್ಲಾಕ್ ಆಗಲಿದೆ. ನಿಮ್ಮ OTP ಕಳುಹಿಸಿ.")
        self.assertIn("account_threat", result["signals"])
        self.assertIn("credential_request", result["signals"])
        self.assertEqual(result["risk_level"], "HIGH_RISK")

if __name__ == "__main__":
    unittest.main()
