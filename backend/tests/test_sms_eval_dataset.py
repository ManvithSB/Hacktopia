import json
import unittest
from pathlib import Path


FIXTURE = Path(__file__).parent / "fixtures" / "scamshield_sms_eval.jsonl"


class TestSmsEvaluationDataset(unittest.TestCase):
    def test_records_are_valid_synthetic_multilingual_examples(self):
        examples = [
            json.loads(line)
            for line in FIXTURE.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertEqual(len(examples), 33)
        self.assertEqual(len({example["id"] for example in examples}), 33)

        supported_classes = {"scam", "legitimate", "suspicious_uncertain"}
        supported_languages = {"en", "hi", "kn"}
        for example in examples:
            with self.subTest(example=example["id"]):
                self.assertIs(example["synthetic"], True)
                self.assertIn(example["expected_classification"], supported_classes)
                self.assertIn(example["language_code"], supported_languages)
                self.assertTrue(example["message"].strip())
                self.assertTrue(example["risk_indicators"])
                self.assertTrue(example["explanation"])
                self.assertTrue(example["false_positive_note"])
                self.assertTrue(example["false_negative_note"])
                if example["language_code"] in {"hi", "kn"}:
                    self.assertIs(example["native_speaker_review_required"], True)

        self.assertEqual(
            {example["language_code"] for example in examples},
            supported_languages
        )


if __name__ == "__main__":
    unittest.main()
