import unittest
from fastapi.testclient import TestClient
from backend.main import app

class TestAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_check(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_valid_analyze_request(self):
        payload = {
            "message": "Your electricity bill is overdue. Pay rs 850 immediately.",
            "url": "https://example.com",
            "qr_payload": "some_qr_data",
            "payee": "ABC Electricity",
            "amount": 850.0,
            "currency": "INR"
        }
        response = self.client.post("/analyze", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("interaction_id", data)
        self.assertEqual(data["risk_level"], "SUSPICIOUS")
        self.assertEqual(data["recommendation"], "VERIFY")
        self.assertGreaterEqual(data["score"], 0)
        self.assertEqual(data["coverage"]["message"], "analyzed")
        self.assertEqual(data["coverage"]["url"], "analyzed")
        self.assertEqual(data["coverage"]["qr"], "unverified")
        self.assertEqual(data["coverage"]["payment"], "analyzed")
        self.assertTrue(any("not available yet" in reason for reason in data["reasons"]))

    def test_message_only_request(self):
        payload = {
            "message": "Hello friend, I need money."
        }
        response = self.client.post("/analyze", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["coverage"]["message"], "analyzed")
        self.assertEqual(data["coverage"]["url"], "not_provided")
        self.assertEqual(data["coverage"]["qr"], "not_provided")
        self.assertEqual(data["coverage"]["payment"], "not_provided")

    def test_message_and_payment_request(self):
        payload = {
            "message": "Please pay for your order.",
            "payee": "Fake Store",
            "amount": 500
        }
        response = self.client.post("/analyze", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["coverage"]["message"], "analyzed")
        self.assertEqual(data["coverage"]["payment"], "insufficient")
        self.assertEqual(data["risk_level"], "SUSPICIOUS")
        self.assertTrue(any("not enough message information" in reason for reason in data["reasons"]))

    def test_empty_request_rejection(self):
        payload = {}
        response = self.client.post("/analyze", json=payload)
        self.assertEqual(response.status_code, 422)  # Unprocessable Entity
        
        # Or testing with all fields explicitly set to None/empty
        payload = {
            "message": None,
            "url": None,
            "qr_payload": None,
            "payee": None,
            "amount": None
        }
        response = self.client.post("/analyze", json=payload)
        self.assertEqual(response.status_code, 422)

    def test_negative_amount_rejection(self):
        payload = {
            "message": "Test",
            "amount": -100.5
        }
        response = self.client.post("/analyze", json=payload)
        self.assertEqual(response.status_code, 422)
        data = response.json()
        self.assertIn("detail", data)

    def test_end_to_end_correlation_mismatch(self):
        payload = {
            "message": "Pay to ABC Electricity. The bill is Rs 850. Pay immediately.",
            "payee": "Rahul Kumar",
            "amount": 900,
            "currency": "INR"
        }
        response = self.client.post("/analyze", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Message score 15 plus the existing 20 + 25 + 10 correlation weights.
        self.assertEqual(data["score"], 70)
        self.assertEqual(data["risk_level"], "HIGH_RISK")
        self.assertEqual(data["recommendation"], "STOP")
        self.assertEqual(data["assessment_status"], "ASSESSED")
        self.assertEqual(len(data["findings"]["payments"]), 1)
        self.assertEqual(
            data["findings"]["payments"][0]["signals"],
            ["amount_mismatch", "payee_mismatch", "payment_context_mismatch"]
        )
        for signal in (
            "amount_mismatch",
            "payee_mismatch",
            "payment_context_mismatch",
        ):
            self.assertEqual(data["signals"].count(signal), 1)
        self.assertIn(
            "The payment amount does not match the amount mentioned in the message.",
            data["reasons"]
        )
        self.assertIn(
            "The payment recipient does not match the recipient described in the message.",
            data["reasons"]
        )
        self.assertIn(
            "The payment request does not fully match the context described in the message.",
            data["reasons"]
        )

    def test_end_to_end_correlation_match(self):
        payload = {
            "message": "Your electricity bill is ₹850. Pay to ABC Electricity.",
            "payee": "ABC Electricity",
            "amount": 850,
            "currency": "INR"
        }
        response = self.client.post("/analyze", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        
        self.assertNotIn("payee_mismatch", data["signals"])
        self.assertNotIn("amount_mismatch", data["signals"])
        self.assertEqual(data["risk_level"], "SAFE")
        self.assertEqual(data["score"], 0)
        self.assertEqual(data["recommendation"], "PROCEED")
        self.assertEqual(data["assessment_status"], "ASSESSED")
        self.assertEqual(data["coverage"]["payment"], "analyzed")
        self.assertFalse(any("mismatch" in reason.lower() for reason in data["reasons"]))

    def test_url_only_is_not_reported_as_a_detected_scam(self):
        response = self.client.post("/analyze", json={"url": "https://example.com"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["risk_level"], "SAFE")
        self.assertEqual(data["recommendation"], "VERIFY")
        self.assertEqual(data["score"], 0)
        self.assertEqual(data["signals"], [])
        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(data["coverage"]["url"], "analyzed")
        self.assertEqual(data["findings"]["urls"][0]["status"], "indeterminate")
        self.assertEqual(
            data["findings"]["urls"][0]["reputation_check_status"],
            "unverified"
        )
        self.assertEqual(data["findings"]["urls"][0]["threat_verdict"], "unknown")
        self.assertTrue(any("not a finding" in reason for reason in data["reasons"]))

    def test_qr_only_is_not_reported_as_a_detected_scam(self):
        response = self.client.post("/analyze", json={"qr_payload": "upi://pay?pa=merchant@example"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["risk_level"], "SAFE")
        self.assertEqual(data["recommendation"], "VERIFY")
        self.assertEqual(data["score"], 0)
        self.assertEqual(data["signals"], [])
        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(data["coverage"]["qr"], "analyzed")
        self.assertEqual(data["findings"]["qr"]["payload_type"], "upi")
        self.assertIsNotNone(data["findings"]["qr"]["payment"])
        self.assertEqual(data["findings"]["qr"]["payment"]["upi_id"], "merchant@example")

    def test_payment_only_requires_verification(self):
        response = self.client.post("/analyze", json={"payee": "Unknown", "amount": 500})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["risk_level"], "SAFE")
        self.assertEqual(data["recommendation"], "VERIFY")
        self.assertEqual(data["score"], 0)
        self.assertEqual(data["signals"], [])
        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(data["coverage"]["payment"], "insufficient")
        self.assertEqual(data["findings"]["payments"], [])
        self.assertTrue(any("not enough message information" in reason for reason in data["reasons"]))

    def test_whitespace_only_message_is_rejected(self):
        response = self.client.post("/analyze", json={"message": " \t\n "})
        self.assertEqual(response.status_code, 422)

    def test_whitespace_message_with_url_is_not_analyzed(self):
        response = self.client.post(
            "/analyze",
            json={"message": "   ", "url": "https://example.com"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["risk_level"], "SAFE")
        self.assertEqual(data["recommendation"], "VERIFY")
        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(data["score"], 0)
        self.assertEqual(data["coverage"]["message"], "insufficient")
        self.assertEqual(data["coverage"]["url"], "analyzed")

    def test_blank_url_with_message_is_insufficient_and_explained(self):
        response = self.client.post(
            "/analyze",
            json={"message": "Your order has been delivered successfully.", "url": "   "}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["risk_level"], "SAFE")
        self.assertEqual(data["recommendation"], "VERIFY")
        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(data["score"], 0)
        self.assertEqual(data["coverage"]["url"], "insufficient")
        self.assertTrue(any("could not be checked" in reason for reason in data["reasons"]))

    def test_neutral_message_with_url_requires_verification(self):
        response = self.client.post(
            "/analyze",
            json={"message": "Your order has been delivered successfully.", "url": "https://example.com"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["risk_level"], "SAFE")
        self.assertEqual(data["recommendation"], "VERIFY")
        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(data["score"], 0)
        self.assertEqual(data["signals"], [])
        self.assertEqual(data["coverage"]["message"], "analyzed")
        self.assertEqual(data["coverage"]["url"], "analyzed")
        self.assertTrue(any("not a finding" in reason for reason in data["reasons"]))

    def test_legitimate_message_remains_safe(self):
        response = self.client.post(
            "/analyze",
            json={"message": "Your order has been delivered successfully."}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["risk_level"], "SAFE")
        self.assertEqual(data["recommendation"], "PROCEED")
        self.assertEqual(data["score"], 0)
        self.assertEqual(data["signals"], [])
        self.assertEqual(data["coverage"]["message"], "analyzed")

    def test_existing_credential_scam_remains_high_risk(self):
        response = self.client.post(
            "/analyze",
            json={"message": "Your account will be suspended. Send your OTP and UPI PIN to verify."}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["risk_level"], "HIGH_RISK")
        self.assertEqual(data["recommendation"], "STOP")
        self.assertEqual(data["score"], 100)
        self.assertIn("account_threat", data["signals"])
        self.assertIn("credential_request", data["signals"])
        self.assertIn("suspicious_intent", data["signals"])
        self.assertEqual(data["coverage"]["url"], "not_provided")

    def test_api_response_contract_uses_existing_fields_and_values(self):
        response = self.client.post(
            "/analyze",
            json={"message": "Your order has been delivered successfully."}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(
            set(data),
            {
                "interaction_id", "risk_level", "score", "signals", "reasons",
                "recommendation", "coverage", "assessment_status", "findings"
            }
        )
        self.assertNotIn("url_findings", data)
        self.assertNotIn("payment_findings", data)
        self.assertNotIn("qr_finding", data)
        self.assertIsInstance(data["interaction_id"], str)
        self.assertIsInstance(data["score"], int)
        self.assertIn(data["risk_level"], {"SAFE", "SUSPICIOUS", "HIGH_RISK"})
        self.assertIn(data["recommendation"], {"PROCEED", "VERIFY", "STOP"})
        self.assertGreaterEqual(data["score"], 0)
        self.assertLessEqual(data["score"], 100)
        self.assertIsInstance(data["signals"], list)
        self.assertIsInstance(data["reasons"], list)
        self.assertIsInstance(data["coverage"], dict)
        self.assertEqual(data["assessment_status"], "ASSESSED")
        self.assertIsInstance(data["findings"], dict)
        self.assertEqual(
            set(data["findings"]),
            {"message", "urls", "qr", "payments"}
        )

    def test_neutral_message_with_unverified_url_requires_verification(self):
        response = self.client.post(
            "/analyze",
            json={
                "message": "A neutral note with a link: https://example.com",
                "url": "https://example.com"
            }
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertNotEqual(data["recommendation"], "PROCEED")
        self.assertEqual(data["coverage"]["url"], "analyzed")
        self.assertEqual(
            data["findings"]["urls"][0]["reputation_check_status"],
            "unverified"
        )

    def test_url_embedded_in_message_is_recorded_as_unverified_evidence(self):
        response = self.client.post(
            "/analyze",
            json={"message": "Here is the page: https://example.com"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertNotEqual(data["recommendation"], "PROCEED")
        self.assertEqual(data["coverage"]["url"], "analyzed")
        self.assertEqual(data["findings"]["urls"][0]["reputation_check_status"], "unverified")
        self.assertTrue(any("could not be checked" in reason for reason in data["reasons"]))

    def test_qr_mentioned_in_message_is_recorded_as_unsupported_evidence(self):
        response = self.client.post(
            "/analyze",
            json={"message": "A QR code is printed on the receipt."}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertNotEqual(data["recommendation"], "PROCEED")
        self.assertEqual(data["score"], 0)
        self.assertEqual(data["coverage"]["qr"], "unsupported")
        self.assertTrue(any("QR information" in reason for reason in data["reasons"]))

    def test_combined_message_and_payment_score_stays_within_range(self):
        response = self.client.post(
            "/analyze",
            json={
                "message": (
                    "Your account will be blocked. Send your OTP. "
                    "Pay to Example Store Rs 100."
                ),
                "payee": "Different Store",
                "amount": 200
            }
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["risk_level"], "HIGH_RISK")
        self.assertGreaterEqual(data["score"], 0)
        self.assertLessEqual(data["score"], 100)
        self.assertIsInstance(data["coverage"], dict)
        self.assertEqual(set(data["coverage"]), {"message", "url", "qr", "payment"})
        self.assertTrue(all(isinstance(value, str) for value in data["coverage"].values()))
        self.assertIn(data["risk_level"], {"SAFE", "SUSPICIOUS", "HIGH_RISK"})
        self.assertIn(data["recommendation"], {"PROCEED", "VERIFY", "STOP"})

    def test_qr_url_finding_is_preserved(self):
        response = self.client.post(
            "/analyze",
            json={"qr_payload": "https://example.com/pay?ref=qr"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(data["recommendation"], "VERIFY")
        self.assertEqual(data["findings"]["qr"]["payload_type"], "url")
        self.assertEqual(
            data["findings"]["qr"]["url"]["normalized_url"],
            "https://example.com/pay?ref=qr"
        )
        self.assertEqual(
            data["findings"]["qr"]["url"]["reputation_check_status"],
            "unverified"
        )

    def test_qr_upi_finding_is_preserved(self):
        response = self.client.post(
            "/analyze",
            json={
                "qr_payload": (
                    "upi://pay?pa=merchant%40example.com"
                    "&pn=Merchant&am=25&cu=INR"
                )
            }
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(data["recommendation"], "VERIFY")
        self.assertEqual(data["findings"]["qr"]["payload_type"], "upi")
        self.assertEqual(
            data["findings"]["qr"]["payment"]["upi_id"],
            "merchant@example.com"
        )
        self.assertEqual(data["findings"]["qr"]["payment"]["amount"], 25.0)
        self.assertEqual(data["findings"]["qr"]["payment"]["currency"], "INR")

    def test_unsupported_qr_is_incomplete_and_requires_verification(self):
        response = self.client.post(
            "/analyze",
            json={"qr_payload": "unrecognized QR content"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["assessment_status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(data["recommendation"], "VERIFY")
        self.assertEqual(data["findings"]["qr"]["payload_type"], "unsupported_payload")
        self.assertEqual(data["findings"]["qr"]["status"], "indeterminate")

    def test_incomplete_assessments_never_recommend_proceed(self):
        payloads = [
            {"url": "https://example.com"},
            {"qr_payload": "https://example.com"},
            {"qr_payload": "upi://pay?pa=merchant%40example.com&am=25"},
            {"qr_payload": "unrecognized QR content"},
            {"message": "A neutral note with a link: https://example.com"},
            {"payee": "Unknown", "amount": 500},
        ]
        for payload in payloads:
            with self.subTest(payload=payload):
                response = self.client.post("/analyze", json=payload)
                self.assertEqual(response.status_code, 200)
                data = response.json()
                self.assertEqual(
                    data["assessment_status"],
                    "INSUFFICIENT_EVIDENCE"
                )
                self.assertNotEqual(data["recommendation"], "PROCEED")

if __name__ == "__main__":
    unittest.main()
