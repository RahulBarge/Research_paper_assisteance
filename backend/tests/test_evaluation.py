import json
from pathlib import Path

import pytest

from app.evaluation.metrics import ranking_metrics


def test_ranking_metrics_cover_mrr_recall_and_unanswerable_queries():
    metrics = ranking_metrics([["a", "b", "c"], ["x"]], [{"b", "c"}, set()], k=2)
    assert metrics.recall_at_k == 0.5
    assert metrics.hit_at_k == 1.0
    assert metrics.mean_reciprocal_rank == 0.5
    assert metrics.query_count == 1


def test_ranking_metrics_reject_mismatched_inputs():
    with pytest.raises(ValueError):
        ranking_metrics([["a"]], [], k=1)


def test_golden_corpus_has_fifty_unique_questions_and_valid_evidence():
    path = Path(__file__).resolve().parents[2] / "evaluation" / "datasets" / "golden_research.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    chunks = {item["id"] for item in data["documents"]}
    assert len(data["samples"]) == 50
    assert len({sample["id"] for sample in data["samples"]}) == 50
    assert all(set(sample["relevant_chunk_ids"]) <= chunks for sample in data["samples"])
    assert sum(not sample["answerable"] for sample in data["samples"]) >= 1
