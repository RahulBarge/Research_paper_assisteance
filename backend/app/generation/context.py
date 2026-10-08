"""Basic evidence formatting that preserves source references."""

from app.retrieval.models import RetrievedChunk


def build_context(chunks: list[RetrievedChunk]) -> tuple[str, list[dict[str, object]]]:
    blocks: list[str] = []
    sources: list[dict[str, object]] = []
    for index, chunk in enumerate(chunks, start=1):
        name = str(chunk.metadata.get("document_name") or chunk.metadata.get("filename") or "Source document")
        page = f"Page: {chunk.page}" if chunk.page is not None else "Page: not available"
        section = f"Section: {chunk.section}" if chunk.section else "Section: not available"
        blocks.append(f"[SOURCE {index}]\nDocument: {name}\n{page}\n{section}\nTEXT:\n{chunk.text}")
        sources.append(
            {
                "source_number": index,
                "chunk_id": chunk.chunk_id,
                "document_id": chunk.document_id,
                "document_name": name,
                "page": chunk.page,
                "section": chunk.section,
                "text": chunk.text,
                "score": chunk.score,
                "metadata": chunk.metadata,
            }
        )
    return "\n\n".join(blocks), sources
