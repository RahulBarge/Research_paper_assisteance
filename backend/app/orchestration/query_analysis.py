"""Deterministic query classification and selective Gemini rewriting."""

from dataclasses import dataclass
from enum import StrEnum
import logging
from pathlib import Path
import re
from typing import Protocol

from google.genai import types

from app.core.clients import get_gemini_client
from app.core.config import get_settings

logger = logging.getLogger(__name__)


class QueryCategory(StrEnum):
    FACTUAL = "FACTUAL"
    METHODOLOGY = "METHODOLOGY"
    RESULT = "RESULT"
    SUMMARY = "SUMMARY"
    COMPARISON = "COMPARISON"
    DEFINITION = "DEFINITION"
    LIMITATION = "LIMITATION"
    CITATION_LOOKUP = "CITATION_LOOKUP"


@dataclass(frozen=True, slots=True)
class QueryAnalysis:
    category: QueryCategory
    rewritten_query: str
    was_rewritten: bool


class RewriteClient(Protocol):
    def generate_content(self, *, model: str, contents: str, config: object) -> object: ...


class QueryAnalysisService:
    def __init__(self, client: RewriteClient | None = None) -> None:
        self.settings = get_settings()
        self.client = client

    @staticmethod
    def classify(question: str) -> QueryCategory:
        query = question.casefold()
        rules = (
            (QueryCategory.CITATION_LOOKUP, r"\b(cit(?:e|ed|ation)|reference|authors?|published|year)\b"),
            (QueryCategory.COMPARISON, r"\b(compare|comparison|versus|vs\.?|difference|similarit|both)\b"),
            (QueryCategory.METHODOLOGY, r"\b(method|methodology|approach|architecture|train(?:ed|ing)?|procedure)\b"),
            (QueryCategory.RESULT, r"\b(result|finding|accuracy|performance|outcome|achiev|improv)\b"),
            (QueryCategory.SUMMARY, r"\b(summar(?:y|ize|ise)|overview|main contribution|abstract)\b"),
            (QueryCategory.DEFINITION, r"\b(define|definition|what does .+ mean|meaning of)\b"),
            (QueryCategory.LIMITATION, r"\b(limitations?|weakness|threats?|future work)\b"),
        )
        for category, pattern in rules:
            if re.search(pattern, query):
                return category
        return QueryCategory.FACTUAL

    @staticmethod
    def needs_rewrite(question: str, history: list[dict[str, str]]) -> bool:
        return bool(history) and (
            len(re.findall(r"\w+", question)) <= 8
            or bool(re.search(r"\b(it|they|them|their|this|that|these|those|former|latter|its|he|she)\b", question, re.I))
        )

    def analyze(self, question: str, history: list[dict[str, str]] | None = None) -> QueryAnalysis:
        conversation = history or []
        category = self.classify(question)
        if not self.needs_rewrite(question, conversation):
            return QueryAnalysis(category, question, False)
        try:
            client = self.client or get_gemini_client().models
            history_text = "\n".join(f"{item['role']}: {item['content']}" for item in conversation)
            prompt_path = self._prompt_path()
            prompt = prompt_path.read_text(encoding="utf-8").format(history=history_text, question=question)
            response = client.generate_content(
                model=self.settings.gemini_generation_model,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0),
            )
            rewritten = re.sub(r"\s+", " ", (getattr(response, "text", None) or "").strip())
            if not rewritten:
                return QueryAnalysis(category, question, False)
            return QueryAnalysis(category, rewritten, rewritten.casefold() != question.casefold())
        except Exception:
            logger.warning("Contextual query rewrite failed; using the original question")
            return QueryAnalysis(category, question, False)

    def _prompt_path(self) -> Path:
        version = self.settings.query_rewrite_prompt_version
        for root in (Path.cwd() / "prompts", Path(__file__).parents[3] / "prompts"):
            path = root / "query_rewrite" / f"{version}.txt"
            if path.is_file():
                return path
        raise FileNotFoundError("Query rewrite prompt is unavailable")
