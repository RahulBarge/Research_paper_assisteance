"""Deterministic retrieval and citation metrics for repeatable experiments."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class RankingMetrics:
    recall_at_k: float
    hit_at_k: float
    mean_reciprocal_rank: float
    query_count: int


def ranking_metrics(
    rankings: list[list[str]],
    relevant_ids: list[set[str]],
    *,
    k: int = 6,
) -> RankingMetrics:
    if len(rankings) != len(relevant_ids):
        raise ValueError("Each ranking must have one relevance set")
    eligible = [(rank, relevant) for rank, relevant in zip(rankings, relevant_ids, strict=True) if relevant]
    if not eligible:
        return RankingMetrics(1.0, 1.0, 1.0, 0)
    recalls: list[float] = []
    hits: list[float] = []
    reciprocal_ranks: list[float] = []
    for ranking, relevant in eligible:
        top = ranking[:k]
        found = relevant.intersection(top)
        recalls.append(len(found) / len(relevant))
        hits.append(float(bool(found)))
        reciprocal_ranks.append(next((1.0 / (index + 1) for index, item in enumerate(top) if item in relevant), 0.0))
    return RankingMetrics(
        recall_at_k=sum(recalls) / len(recalls),
        hit_at_k=sum(hits) / len(hits),
        mean_reciprocal_rank=sum(reciprocal_ranks) / len(reciprocal_ranks),
        query_count=len(eligible),
    )


def metrics_dict(metrics: RankingMetrics) -> dict[str, float | int]:
    return asdict(metrics)
