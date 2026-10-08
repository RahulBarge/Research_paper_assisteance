"""Evidence deduplication, ordering, and token-budgeted context construction."""

import re

from app.chunking.service import TOKEN_PATTERN
from app.core.config import get_settings
from app.retrieval.models import RetrievedChunk


class ContextBuilder:
    def __init__(self, max_tokens: int | None = None) -> None:
        self.max_tokens = max_tokens or get_settings().context_token_limit

    def build(self, chunks: list[RetrievedChunk]) -> tuple[str, list[dict[str, object]]]:
        blocks: list[str] = []
        sources: list[dict[str, object]] = []
        seen: set[str] = set()
        used_tokens = 0
        for chunk in sorted(chunks, key=lambda item: item.score, reverse=True):
            normalized = re.sub(r"\s+", " ", chunk.text).strip().casefold()
            if not normalized or normalized in seen:
                continue
            tokens = list(TOKEN_PATTERN.finditer(chunk.text))
            remaining = self.max_tokens - used_tokens
            if remaining <= 0:
                break
            text = chunk.text
            if len(tokens) > remaining:
                if not sources:
                    text = text[: tokens[remaining - 1].end()]
                    tokens = tokens[:remaining]
                else:
                    continue
            used_tokens += len(tokens)
            seen.add(normalized)
            source_number = len(sources) + 1
            name = str(chunk.metadata.get("document_name") or chunk.metadata.get("filename") or "Source document")
            page = f"Page: {chunk.page}" if chunk.page is not None else "Page: not available"
            section = f"Section: {chunk.section}" if chunk.section else "Section: not available"
            blocks.append(f"[SOURCE {source_number}]\nDocument: {name}\n{page}\n{section}\nTEXT:\n{text}")
            sources.append(
                {
                    "source_number": source_number,
                    "chunk_id": chunk.chunk_id,
                    "document_id": chunk.document_id,
                    "document_name": name,
                    "page": chunk.page,
                    "section": chunk.section,
                    "text": text,
                    "score": chunk.score,
                    "metadata": chunk.metadata,
                }
            )
        return "\n\n".join(blocks), sources


def build_context(
    chunks: list[RetrievedChunk], *, max_tokens: int | None = None
) -> tuple[str, list[dict[str, object]]]:
    return ContextBuilder(max_tokens).build(chunks)
