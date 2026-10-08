"""Run and persist explicit Ragas evaluation jobs."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.evaluation.ragas_evaluator import RagasEvaluationError, evaluate_with_ragas
from app.models.evaluation import EvaluationRun

router = APIRouter(prefix="/evaluation", tags=["evaluation"])


class EvaluationSample(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    answer: str = Field(min_length=1, max_length=12000)
    contexts: list[str] = Field(min_length=1, max_length=30)
    reference: str = Field(min_length=1, max_length=12000)


class EvaluationRequest(BaseModel):
    name: str = Field(default="Manual Ragas evaluation", min_length=1, max_length=200)
    samples: list[EvaluationSample] = Field(min_length=1, max_length=200)

    @field_validator("name")
    @classmethod
    def nonblank_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Evaluation name cannot be blank")
        return value


class EvaluationResponse(BaseModel):
    run_id: UUID
    name: str
    status: str
    metrics: dict[str, float]
    thresholds: dict[str, float]
    passed: bool


@router.post("/run", response_model=EvaluationResponse, status_code=201)
def run_evaluation(request: EvaluationRequest, session: Session = Depends(get_db)) -> EvaluationResponse:
    settings = get_settings()
    started_at = datetime.now(UTC)
    try:
        metrics = evaluate_with_ragas([sample.model_dump() for sample in request.samples])
    except RagasEvaluationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    thresholds = {
        "faithfulness": settings.ragas_faithfulness_threshold,
        "answer_relevancy": settings.ragas_answer_relevance_threshold,
        "context_relevance": settings.ragas_context_relevance_threshold,
        "context_recall": settings.ragas_context_recall_threshold,
    }
    passed = all(metrics.get(key, 0.0) >= threshold for key, threshold in thresholds.items())
    run = EvaluationRun(
        name=request.name.strip(), status="PASSED" if passed else "FAILED",
        config_json={
            "sample_count": len(request.samples), "generation_model": settings.gemini_generation_model,
            "embedding_model": settings.gemini_embedding_model, "prompt_version": settings.prompt_version,
        },
        metrics_json={"metrics": metrics, "thresholds": thresholds, "passed": passed},
        started_at=started_at, finished_at=datetime.now(UTC),
    )
    session.add(run)
    session.commit()
    return EvaluationResponse(run_id=run.id, name=run.name, status=run.status, metrics=metrics, thresholds=thresholds, passed=passed)
