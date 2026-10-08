"""Format-specific document parser implementations."""

from app.ingestion.parsers.base import DocumentParser, ParsedDocument, ParsedSection
from app.ingestion.parsers.markdown import MarkdownParser
from app.ingestion.parsers.pdf import PDFParser
from app.ingestion.parsers.text import TextParser
from app.ingestion.parsers.web import WebParser


def get_parser(filename: str) -> DocumentParser:
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    parsers: dict[str, DocumentParser] = {
        "pdf": PDFParser(),
        "md": MarkdownParser(),
        "markdown": MarkdownParser(),
        "txt": TextParser(),
    }
    try:
        return parsers[extension]
    except KeyError as exc:
        raise ValueError("Unsupported document format; use PDF, Markdown, or TXT") from exc


__all__ = ["DocumentParser", "ParsedDocument", "ParsedSection", "MarkdownParser", "PDFParser", "TextParser", "WebParser", "get_parser"]
