"""Score generated golden-set answers with Ragas and the configured Gemini models."""

import argparse
import json
import sys
from pathlib import Path
from app.core.config import get_settings  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.evaluation.ragas_evaluator import evaluate_with_ragas  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path, help="JSON array of question/answer/contexts/reference records")
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation" / "results" / "ragas.json")
    args = parser.parse_args()
    samples = json.loads(args.input.read_text(encoding="utf-8"))
    result = evaluate_with_ragas(samples)
    settings = get_settings()
    thresholds = {
        "faithfulness": settings.ragas_faithfulness_threshold,
        "answer_relevancy": settings.ragas_answer_relevance_threshold,
        "context_relevance": settings.ragas_context_relevance_threshold,
        "context_recall": settings.ragas_context_recall_threshold,
    }
    result = {
        "metrics": result,
        "thresholds": thresholds,
        "passed": all(result.get(metric, 0.0) >= threshold for metric, threshold in thresholds.items()),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
