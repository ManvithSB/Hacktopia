import unittest
from backend.engine.explanations import get_reason
from fastapi.testclient import TestClient
from backend.main import app

class TestExplanations(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_english_explanation(self):
        reason = get_reason("urgent_language", "en")
        self.assertEqual(reason, "The message creates urgency and pressures you to act quickly.")

    def test_hindi_explanation(self):
        reason = get_reason("urgent_language", "hi")
        self.assertEqual(reason, "यह संदेश जल्दी कार्रवाई करने का दबाव बनाता है।")

    def test_kannada_explanation(self):
        reason = get_reason("urgent_language", "kn")
        self.assertEqual(reason, "ಈ ಸಂದೇಶವು ತ್ವರಿತವಾಗಿ ಕ್ರಮ ಕೈಗೊಳ್ಳುವಂತೆ ಒತ್ತಡ ಹೇರುತ್ತದೆ.")

    def test_all_detector_signals_have_translations(self):
        from backend.engine.explanations import TRANSLATIONS
        from backend.engine.message_shield import SIGNAL_PATTERNS
        signals = [
            "urgent_language", "account_threat", "kyc_pressure", "impersonation", 
            "credential_request", "payment_pressure", "suspicious_intent", 
            "lottery_prize_scam", "refund_reward_scam", "amount_mismatch", 
            "payee_mismatch", "payment_context_mismatch",
            *SIGNAL_PATTERNS.keys(), "no_known_indicators"
        ]
        for sig in signals:
            self.assertIn(sig, TRANSLATIONS)
            self.assertIn("en", TRANSLATIONS[sig])
            self.assertIn("hi", TRANSLATIONS[sig])
            self.assertIn("kn", TRANSLATIONS[sig])

    def test_unassessed_evidence_explanations_are_localized(self):
        from backend.engine.explanations import TRANSLATIONS
        reason_codes = [
            "evidence_message_insufficient",
            "evidence_url_not_evaluated",
            "evidence_qr_not_evaluated",
            "evidence_payment_insufficient",
            "evidence_image_qr_not_evaluated"
        ]
        for code in reason_codes:
            self.assertIn(code, TRANSLATIONS)
            for language in ("en", "hi", "kn"):
                with self.subTest(code=code, language=language):
                    self.assertTrue(get_reason(code, language))

    def test_unsupported_language_fallback(self):
        reason = get_reason("urgent_language", "fr")
        self.assertEqual(reason, "The message creates urgency and pressures you to act quickly.")

    def test_uppercase_language_code(self):
        reason = get_reason("urgent_language", "HI")
        self.assertEqual(reason, "यह संदेश जल्दी कार्रवाई करने का दबाव बनाता है।")

    def test_api_english(self):
        payload = {
            "message": "URGENT! Complete KYC immediately.",
            "language": "en"
        }
        response = self.client.post("/analyze", json=payload)
        data = response.json()
        reasons = data["reasons"]
        self.assertIn("The message creates urgency and pressures you to act quickly.", reasons)

    def test_api_hindi(self):
        payload = {
            "message": "तुरंत करें! KYC पूरा करें।",
            "language": "hi"
        }
        response = self.client.post("/analyze", json=payload)
        data = response.json()
        reasons = data["reasons"]
        self.assertIn("यह संदेश जल्दी कार्रवाई करने का दबाव बनाता है।", reasons)

    def test_api_kannada(self):
        payload = {
            "message": "ತಕ್ಷಣ! KYC ಪೂರ್ಣಗೊಳಿಸಿ.",
            "language": "kn"
        }
        response = self.client.post("/analyze", json=payload)
        data = response.json()
        reasons = data["reasons"]
        self.assertIn("ಈ ಸಂದೇಶವು ತ್ವರಿತವಾಗಿ ಕ್ರಮ ಕೈಗೊಳ್ಳುವಂತೆ ಒತ್ತಡ ಹೇರುತ್ತದೆ.", reasons)

    def test_api_localizes_unassessed_evidence(self):
        response = self.client.post(
            "/analyze",
            json={"url": "https://example.com", "language": "kn"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["risk_level"], "SAFE")
        self.assertEqual(data["recommendation"], "VERIFY")
        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(data["score"], 0)
        self.assertIn(
            get_reason("evidence_url_not_evaluated", "kn"),
            data["reasons"]
        )

if __name__ == "__main__":
    unittest.main()
