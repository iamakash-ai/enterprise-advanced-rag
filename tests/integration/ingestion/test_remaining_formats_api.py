from io import BytesIO
from uuid import uuid4

import pytest
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches


def presentation_bytes():
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Quarterly plan"
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table
    for row, values in enumerate((("Topic", "Owner"), ("Inventory", "Operations"))):
        for column, text in enumerate(values):
            table.cell(row, column).text = text
    deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = "Next steps"
    content = BytesIO()
    deck.save(content)
    return content.getvalue()


def workbook_bytes():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Inventory"
    sheet.append(["Item", "Count"])
    sheet.append(["Widget", 9])
    workbook.create_sheet("Summary").append(["Totals", 9])
    content = BytesIO()
    workbook.save(content)
    workbook.close()
    return content.getvalue()


@pytest.mark.parametrize("strategy", ["docling", "native"])
@pytest.mark.parametrize(
    ("filename", "data", "mime", "native", "expected"),
    [
        ("deck.pptx", presentation_bytes, "application/vnd.openxmlformats-officedocument.presentationml.presentation", "python-pptx", "Inventory"),
        ("inventory.xlsx", workbook_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "openpyxl", "Widget"),
        ("index.html", lambda: b"<h1>Guide</h1><p>Widget instructions</p>", "text/html", "beautifulsoup", "Widget"),
        ("notes.md", lambda: b"# Guide\n\nWidget instructions", "text/markdown", "text", "Widget"),
    ],
)
def test_upload_and_parse_remaining_formats(client, parser_settings, strategy, filename, data, mime, native, expected):
    parser_settings.PARSER_PROVIDER = strategy
    parser_settings.PARSER_FALLBACK_ENABLED = False
    uploaded = client.post("/api/v1/documents/upload", files={"file": (filename, data(), mime)})
    assert uploaded.status_code == 201, uploaded.json()

    document_id = uploaded.json()["document_id"]
    result = client.post(f"/api/v1/documents/{document_id}/parse")
    assert result.status_code == 200, result.json()
    parsed = result.json()
    assert parsed["parser"] == (native if strategy == "native" else "docling")
    assert parsed["filename"] == filename and expected in parsed["content"]
    if filename.endswith(".pptx"):
        assert {block["page_number"] for block in parsed["blocks"]} >= {1, 2}
    if filename.endswith(".xlsx"):
        assert {block["metadata"].get("sheet_name") for block in parsed["blocks"]} >= {"Inventory", "Summary"}
    if filename.endswith((".pptx", ".xlsx")):
        assert any(block["metadata"].get("rows") for block in parsed["blocks"] if block["block_type"] == "table")


def test_unknown_job_and_document(client):
    unknown = uuid4()
    assert client.get(f"/api/v1/jobs/{unknown}").status_code == 404
    assert client.post(f"/api/v1/documents/{unknown}/process").status_code == 404
