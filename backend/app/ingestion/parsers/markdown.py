"""Markdown parser that preserves heading hierarchy as section metadata."""

import re

from app.ingestion.cleaning import clean_text
from app.ingestion.parsers.base import DocumentParser, ParsedDocument, ParsedSection


class MarkdownParser(DocumentParser):
    source_type = "markdown"

    def parse(self, content: bytes, *, filename: str, source_uri: str | None = None) -> ParsedDocument:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("Markdown document must use UTF-8 encoding") from exc
        sections: list[ParsedSection] = []
        heading_stack: list[str] = []
        document_title: str | None = None
        body: list[str] = []

        def emit() -> None:
            value = clean_text("\n".join(body))
            if value:
                sections.append(
                    ParsedSection(
                        text=value,
                        section=heading_stack[0] if heading_stack else None,
                        subsection=heading_stack[-1] if len(heading_stack) > 1 else None,
                    )
                )

        for line in text.splitlines():
            match = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
            if not match:
                body.append(line)
                continue
            emit()
            body.clear()
            level, heading = len(match.group(1)), match.group(2).strip()
            if level == 1 and document_title is None:
                document_title = heading
            heading_stack = heading_stack[: level - 1]
            heading_stack.append(heading)
        emit()
        if not sections:
            raise ValueError("Document contains no readable text")
        title = document_title or filename
        return ParsedDocument(title, self.source_type, source_uri, sections)
