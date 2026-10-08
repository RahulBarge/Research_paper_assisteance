"""Plain text parser."""

from app.ingestion.cleaning import clean_text
from app.ingestion.parsers.base import DocumentParser, ParsedDocument, ParsedSection


class TextParser(DocumentParser):
    source_type = "txt"

    def parse(self, content: bytes, *, filename: str, source_uri: str | None = None) -> ParsedDocument:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("Text document must use UTF-8 encoding") from exc
        cleaned = clean_text(text)
        if not cleaned:
            raise ValueError("Document contains no readable text")
        return ParsedDocument(filename, self.source_type, source_uri, [ParsedSection(cleaned)])
