"""Gemini answer generation with versioned prompt loading and safe failures."""

from pathlib import Path
import logging
from time import perf_counter
from typing import Protocol

from google import genai
from google.genai import types

from app.core.clients import get_gemini_client
from app.core.config import get_settings

logger = logging.getLogger(__name__)


class GenerationModelClient(Protocol):
    def generate_content(self, *, model: str, contents: str, config: object) -> object: ...


class GenerationError(RuntimeError):
    """Raised when answer generation fails or returns no text."""


def _prompt_path(version: str) -> Path:
    candidates = [Path.cwd() / "prompts", Path(__file__).parents[3] / "prompts"]
    for root in candidates:
        path = root / "answer" / f"{version}.txt"
        if path.is_file():
            return path
    raise GenerationError(f"Answer prompt version {version} is unavailable")


class GenerationService:
    def __init__(self, client: GenerationModelClient | None = None) -> None:
        self.settings = get_settings()
        if client is None:
            try:
                client = get_gemini_client().models
            except RuntimeError as exc:
                raise GenerationError("GEMINI_API_KEY is required for answer generation") from exc
        self.client = client

    def generate(
        self,
        question: str,
        context: str,
        *,
        language: str | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> tuple[str, float]:
        prompt_path = _prompt_path(self.settings.prompt_version)
        template = prompt_path.read_text(encoding="utf-8")
        history_text = "\n".join(f"{item['role']}: {item['content']}" for item in (history or [])) or "No prior conversation."
        request = template.format(
            question=question,
            context=context,
            language=language or "the user's language",
            history=history_text,
        )
        started = perf_counter()
        try:
            response = self.client.generate_content(
                model=self.settings.gemini_generation_model,
                contents=request,
                config=types.GenerateContentConfig(temperature=0.2),
            )
            answer = (getattr(response, "text", None) or "").strip()
            if not answer:
                raise GenerationError("Generation service returned an empty answer")
            latency = perf_counter() - started
            logger.info("generation completed", extra={"stage": "gemini_generation", "latency_ms": round(latency * 1000, 2)})
            return answer, latency
        except GenerationError:
            raise
        except Exception as exc:
            logger.warning("Gemini answer generation failed")
            raise GenerationError("Answer generation is temporarily unavailable") from exc

    def generate_stream(
        self,
        question: str,
        context: str,
        *,
        on_chunk,
        language: str | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> tuple[str, float]:
        """Stream Gemini text to an internal verifier before it reaches clients."""
        path = _prompt_path(self.settings.prompt_version)
        template = path.read_text(encoding="utf-8")
        history_text = "\n".join(f"{item['role']}: {item['content']}" for item in (history or [])) or "No prior conversation."
        request = template.format(question=question, context=context, language=language or "the user's language", history=history_text)
        started = perf_counter()
        try:
            stream_method = getattr(self.client, "generate_content_stream", None)
            if stream_method is None:
                answer, _ = self.generate(question, context, language=language, history=history)
                on_chunk(answer)
                return answer, perf_counter() - started
            pieces: list[str] = []
            for item in stream_method(
                model=self.settings.gemini_generation_model,
                contents=request,
                config=types.GenerateContentConfig(temperature=0.2),
            ):
                text = getattr(item, "text", None) or ""
                if text:
                    pieces.append(text)
                    on_chunk(text)
            answer = "".join(pieces).strip()
            if not answer:
                raise GenerationError("Generation service returned no streamed text")
            latency = perf_counter() - started
            logger.info("streamed generation completed", extra={"stage": "gemini_generation", "latency_ms": round(latency * 1000, 2)})
            return answer, latency
        except GenerationError:
            raise
        except Exception as exc:
            logger.warning("Gemini streamed answer generation failed")
            raise GenerationError("Answer generation is temporarily unavailable") from exc
