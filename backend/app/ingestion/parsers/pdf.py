"""PDF text extraction using pypdf, with page metadata and OCR extension point."""

from io import BytesIO

from pypdf import PdfReader

from app.ingestion.cleaning import remove_repeated_page_margins
from app.ingestion.parsers.base import DocumentParser, ParsedDocument, ParsedSection


class PDFParser(DocumentParser):
    source_type = "pdf"

    def parse(self, content: bytes, *, filename: str, source_uri: str | None = None) -> ParsedDocument:
        try:
            reader = PdfReader(BytesIO(content), strict=False)
        except Exception as exc:
            raise ValueError("Unable to read PDF document") from exc
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported")
        raw_pages: list[str] = []
        for page in reader.pages:
            try:
                raw_pages.append(page.extract_text(extraction_mode="layout") or "")
            except Exception:
                raw_pages.append(page.extract_text() or "")
        cleaned_pages = remove_repeated_page_margins(raw_pages)
        sections = [
            ParsedSection(text=page_text, page_number=index)
            for index, page_text in enumerate(cleaned_pages, start=1)
            if page_text
        ]
        if not sections:
            raise ValueError("PDF contains no extractable text; OCR is not enabled")
        metadata = {str(key): str(value) for key, value in (reader.metadata or {}).items() if value is not None}
        title = metadata.get("/Title") or filename
        return ParsedDocument(title, self.source_type, source_uri, sections, metadata)


# OCR can be added as a separate page-level extractor without changing DocumentParser.
