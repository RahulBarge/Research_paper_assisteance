"""Optional Ragas metrics using the configured Gemini model and embeddings."""

from types import ModuleType
import sys
from typing import Any

from app.core.config import get_settings


class RagasEvaluationError(RuntimeError):
    """Raised when optional Ragas evaluation cannot be configured or run."""


def _load_ragas_api():
    # Ragas 0.4.3 imports the removed community Vertex AI module unconditionally.
    # ResearchGPT uses the Google GenAI integration, so provide an inert type for
    # that unrelated import path when the optional module is absent.
    module_name = "langchain_community.chat_models.vertexai"
    if module_name not in sys.modules:
        try:
            __import__(module_name)
        except ModuleNotFoundError as exc:
            if exc.name != module_name:
                raise
            compat = ModuleType(module_name)
            compat.ChatVertexAI = type("ChatVertexAI", (), {})
            sys.modules[module_name] = compat
    from ragas import EvaluationDataset, SingleTurnSample, evaluate
    from ragas.embeddings import GoogleEmbeddings
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics.collections import AnswerRelevancy, ContextRecall, ContextRelevance, Faithfulness
    from langchain_google_genai import ChatGoogleGenerativeAI
    from google import genai

    return EvaluationDataset, SingleTurnSample, evaluate, GoogleEmbeddings, LangchainLLMWrapper, AnswerRelevancy, ContextRecall, ContextRelevance, Faithfulness, ChatGoogleGenerativeAI, genai


def evaluate_with_ragas(samples: list[dict[str, Any]]) -> dict[str, float]:
    settings = get_settings()
    if settings.gemini_api_key is None or not settings.gemini_api_key.get_secret_value():
        raise RagasEvaluationError("GEMINI_API_KEY is required for Ragas evaluation")
    try:
        (
            EvaluationDataset,
            SingleTurnSample,
            evaluate,
            GoogleEmbeddings,
            LangchainLLMWrapper,
            AnswerRelevancy,
            ContextRecall,
            ContextRelevance,
            Faithfulness,
            ChatGoogleGenerativeAI,
            genai,
        ) = _load_ragas_api()
        key = settings.gemini_api_key.get_secret_value()
        client = genai.Client(api_key=key)
        llm = LangchainLLMWrapper(
            ChatGoogleGenerativeAI(model=settings.gemini_generation_model, google_api_key=key)
        )
        embeddings = GoogleEmbeddings(client=client, model=settings.gemini_embedding_model)
        dataset = EvaluationDataset(
            samples=[
                SingleTurnSample(
                    user_input=sample["question"],
                    response=sample["answer"],
                    retrieved_contexts=sample["contexts"],
                    reference=sample["reference"],
                )
                for sample in samples
            ]
        )
        result = evaluate(
            dataset,
            metrics=[
                Faithfulness(llm=llm),
                AnswerRelevancy(llm=llm, embeddings=embeddings),
                ContextRecall(llm=llm),
                ContextRelevance(llm=llm),
            ],
        )
        frame = result.to_pandas()
        return {str(column): float(frame[column].mean()) for column in frame.columns if column in {"faithfulness", "answer_relevancy", "context_recall", "context_relevance"}}
    except RagasEvaluationError:
        raise
    except Exception as exc:
        raise RagasEvaluationError("Ragas evaluation failed; check evaluator configuration and Gemini availability") from exc
