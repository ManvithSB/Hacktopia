
import json
import sys
import argparse
from pathlib import Path
from collections import Counter, defaultdict

from fastapi.testclient import TestClient

# Make the backend package importable when running this script directly.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
BACKEND_DIR = Path(__file__).resolve().parents[1]

from backend.main import app

DATASET = BACKEND_DIR / "tests" / "fixtures" / "scamshield_eval.jsonl"
REPORT = BACKEND_DIR / "tests" / "scamshield_baseline_report.json"

EXPECTED_MAP = {
    "scam": "HIGH_RISK",
    "legitimate": "SAFE",
    "suspicious_uncertain": "SUSPICIOUS",
}

PREDICTED_MAP = {
    "HIGH_RISK": "scam",
    "SAFE": "legitimate",
    "SUSPICIOUS": "suspicious_uncertain",
}

CLASSES = ["scam", "legitimate", "suspicious_uncertain"]

LANGUAGE_MAP = {
    "English": "en",
    "Kannada": "kn",
    "Hindi": "hi",
}

LANGUAGE_NAMES = {code: name for name, code in LANGUAGE_MAP.items()}


def calculate_metrics(actual, predicted, label):
    tp = sum(a == label and p == label for a, p in zip(actual, predicted))
    fp = sum(a != label and p == label for a, p in zip(actual, predicted))
    fn = sum(a == label and p != label for a, p in zip(actual, predicted))

    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall else 0
    )

    return {
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "support": sum(a == label for a in actual),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--report", type=Path, default=REPORT)
    args = parser.parse_args()

    dataset_path = args.dataset.resolve()
    report_path = args.report.resolve()
    with dataset_path.open("r", encoding="utf-8") as file:
        examples = [
            json.loads(line)
            for line in file
            if line.strip()
        ]

    actual = []
    predicted = []
    results = []
    language_results = defaultdict(lambda: {"correct": 0, "total": 0})

    with TestClient(app) as client:
        for example in examples:
            expected = example.get(
                "expected_classification", example.get("label")
            )
            language = example.get("language_code") or LANGUAGE_MAP.get(
                example["language"], example["language"]
            )
            language_name = LANGUAGE_NAMES.get(language, example["language"])

            payload = {
                "message": example.get(
                    "message", example.get("message_or_scenario")
                ),
                "language": language,
            }

            response = client.post("/analyze", json=payload)

            if response.status_code != 200:
                raise RuntimeError(
                    f"{example['id']} failed: "
                    f"HTTP {response.status_code}: {response.text}"
                )

            data = response.json()
            risk_level = data["risk_level"]
            prediction = PREDICTED_MAP.get(risk_level, "unknown")

            actual.append(expected)
            predicted.append(prediction)

            correct = expected == prediction
            language_results[language]["total"] += 1
            language_results[language]["correct"] += int(correct)

            result = {
                "id": example["id"],
                "language": language_name,
                "category": example.get("category"),
                "expected": expected,
                "predicted": prediction,
                "risk_level": risk_level,
                "score": data.get("score"),
                "correct": correct,
                "signals": data.get("signals", []),
                "reasons": data.get("reasons", []),
                "expected_indicators": example.get("risk_indicators", []),
                "native_speaker_review_required": example.get(
                    "native_speaker_review_required", False
                ),
            }
            results.append(result)

            status = "PASS" if correct else "FAIL"
            print(
                f"{status} | {example['id']} | "
                f"{language_name} | expected={expected} | "
                f"predicted={prediction} | score={data.get('score')}"
            )

    total_correct = sum(a == p for a, p in zip(actual, predicted))
    accuracy = total_correct / len(actual) if actual else 0

    metrics = {
        label: calculate_metrics(actual, predicted, label)
        for label in CLASSES
    }

    confusion = {
        label: {
            prediction: sum(
                a == label and p == prediction
                for a, p in zip(actual, predicted)
            )
            for prediction in CLASSES
        }
        for label in CLASSES
    }

    print("\n========== EVALUATION SUMMARY ==========")
    print(f"Total examples: {len(actual)}")
    print(f"Correct: {total_correct}")
    print(f"Incorrect: {len(actual) - total_correct}")
    print(f"Accuracy: {accuracy:.1%}")

    print("\nCLASS METRICS")
    for label, values in metrics.items():
        print(
            f"{label}: "
            f"Precision={values['precision']:.3f}, "
            f"Recall={values['recall']:.3f}, "
            f"F1={values['f1']:.3f}, "
            f"Support={values['support']}"
        )

    print("\nLANGUAGE RESULTS")
    for language, values in language_results.items():
        rate = values["correct"] / values["total"]
        print(
            f"{LANGUAGE_NAMES.get(language, language)}: "
            f"{values['correct']}/{values['total']} "
            f"({rate:.1%})"
        )

    print("\nCONFUSION MATRIX")
    print("Rows = expected, columns = predicted")
    print(json.dumps(confusion, indent=2))

    print("\nMISCLASSIFIED EXAMPLES")
    for result in results:
        if not result["correct"]:
            print(json.dumps(result, ensure_ascii=True))

    language_summary = {
        LANGUAGE_NAMES.get(language, language): values
        for language, values in language_results.items()
    }
    report = {
        "dataset_path": str(dataset_path),
        "dataset_size": len(actual),
        "correct": total_correct,
        "accuracy": round(accuracy, 3),
        "class_metrics": metrics,
        "language_results": language_summary,
        "confusion_matrix": confusion,
        "examples": results,
        "evaluation_note": (
            "Synthetic diagnostic only; not real-world detection accuracy."
        ),
        "native_speaker_review_required": any(
            example.get("native_speaker_review_required", False)
            for example in examples
        ),
    }

    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print(f"\nFull report saved to: {report_path}")


if __name__ == "__main__":
    main()
