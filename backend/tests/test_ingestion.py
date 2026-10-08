from io import BytesIO

import pytest
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, DecodedStreamObject, NameObject

from app.ingestion.parsers import get_parser
from app.ingestion.parsers.web import WebParser


def _text_pdf() -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 72 720 Td (Hello PDF research content) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_pdf_parser_preserves_page_number_and_extracts_text() -> None:
    parsed = get_parser("paper.pdf").parse(_text_pdf(), filename="paper.pdf")

    assert parsed.source_type == "pdf"
    assert "Hello PDF research content" in parsed.text
    assert parsed.sections[0].page_number == 1


def test_markdown_parser_preserves_heading_hierarchy_and_math() -> None:
    parsed = get_parser("notes.md").parse(
        b"# Paper title\n\nIntro\n\n## Method\n\nEquation: $E = mc^2$\n\n### Training\n\nDetails.",
        filename="notes.md",
    )

    assert parsed.title == "Paper title"
    assert parsed.sections[1].section == "Paper title"
    assert parsed.sections[1].subsection == "Method"
    assert "$E = mc^2$" in parsed.sections[1].text
    assert parsed.sections[2].subsection == "Training"


def test_text_parser_normalizes_whitespace_without_damaging_notation() -> None:
    parsed = get_parser("notes.txt").parse("  x_i\t=  2\n\n\nalpha β".encode("utf-8"), filename="notes.txt")

    assert parsed.text == "x_i = 2\n\nalpha \u03b2"


def test_web_parser_extracts_title_headings_and_rejects_local_urls() -> None:
    html = b"<html><title>Research page</title><h1>Results</h1><p>Accuracy was 91%.</p></html>"
    parsed = WebParser().parse(html, filename="example.org", source_uri="https://example.org/paper")

    assert parsed.title == "Research page"
    assert parsed.sections[0].section == "Results"
    assert "91%" in parsed.text
    with pytest.raises(ValueError, match="Private and local"):
        WebParser.validate_url("http://127.0.0.1/admin")


def test_parser_rejects_unsupported_extensions() -> None:
    with pytest.raises(ValueError, match="Unsupported"):
        get_parser("script.exe")
