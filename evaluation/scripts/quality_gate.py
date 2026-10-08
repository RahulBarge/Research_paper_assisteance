"""Run the deterministic golden-set BM25 gate without external services."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.evaluation.metrics import metrics_dict, ranking_metrics  # noqa: E402
from app.retrieval.bm25 import TOKEN_PATTERN  # noqa: E402
from rank_bm25 import BM25Okapi  # noqa: E402


def run_gate(dataset_path: Path, result_path: Path, threshold: float) -> dict:
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    documents = dataset["documents"]
    samples = dataset["samples"]
    tokenize = lambda text: [token.casefold() for token in TOKEN_PATTERN.findall(text)]
    settings = get_settings()
    index = BM25Okapi([tokenize(doc["text"]) for doc in documents], k1=settings.bm25_k1, b=settings.bm25_b)
    rankings = []
    relevant = []
    for sample in samples:
        scores = index.get_scores(tokenize(sample["question"]))
        order = sorted(range(len(scores)), key=lambda i: float(scores[i]), reverse=True)
        rankings.append([documents[i]["id"] for i in order[:6] if scores[i] > 0])
        relevant.append(set(sample["relevant_chunk_ids"]))
    metrics = metrics_dict(ranking_metrics(rankings, relevant, k=6))
    result = {
        "dataset_version": dataset["version"],
        "pipeline": "bm25_offline_baseline",
        "threshold": threshold,
        "bm25": {"k1": settings.bm25_k1, "b": settings.bm25_b, "top_k": 6},
        "passed": metrics["recall_at_k"] >= threshold,
        "metrics": metrics,
    }
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    settings = get_settings()
    default_dataset = Path(__file__).resolve().parents[1] / "datasets" / "golden_research.json"
    default_result = Path(__file__).resolve().parents[1] / "results" / "ci_quality.json"
    output = run_gate(default_dataset, default_result, settings.evaluation_recall_threshold)
    print(json.dumps(output, indent=2))
    raise SystemExit(0 if output["passed"] else 1)
