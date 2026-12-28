from io import BytesIO

import pytest
from pypdf import PdfWriter
from pypdf.generic import ContentStream, DecodedStreamObject, DictionaryObject, NameObject


def pytest_configure(config):
    environment = pytest.MonkeyPatch()
    config.add_cleanup(environment.undo)
    environment.setenv("DATABASE_URL", "postgresql+asyncpg://localhost/test")
    environment.setenv("REDIS_URL", "redis://localhost")
    environment.setenv("QDRANT_URL", "http://localhost:6333")


@pytest.fixture
def parser_settings(monkeypatch):
    from app.core.config import Settings
    from app.ingestion.parsers import router

    monkeypatch.setenv("PARSER_PROVIDER", "docling")
    monkeypatch.setenv("PARSER_FALLBACK_ENABLED", "true")
    monkeypatch.setenv("PDF_PARSER", "default")
    monkeypatch.setenv("DOCX_PARSER", "default")
    monkeypatch.setenv("TXT_PARSER", "text")
    configured = Settings(_env_file=None)
    monkeypatch.setattr(router, "settings", configured)
    return configured


@pytest.fixture
def pdf_bytes():
    def make_pdf(*, encrypted: bool = False) -> bytes:
        writer = PdfWriter()
        page = writer.add_blank_page(width=612, height=792)

        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {
                        NameObject("/F1"): DictionaryObject(
                            {
                                NameObject("/Type"): NameObject("/Font"),
                                NameObject("/Subtype"): NameObject("/Type1"),
                                NameObject("/BaseFont"): NameObject("/Helvetica"),
                            }
                        ),
                    }
                ),
            }
        )
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 18 Tf 72 700 Td (Phase 2.5 PDF sample) Tj ET")
        page.replace_contents(ContentStream(stream, writer))

        if encrypted:
            writer.encrypt("test-password")

        output = BytesIO()
        writer.write(output)
        return output.getvalue()

    return make_pdf



@pytest.fixture
def docx_bytes():
    from docx import Document

    doc = Document()
    doc.add_paragraph("Briefing", style="Title")
    doc.add_heading("Scope", 1)
    doc.add_paragraph("Overview")
    doc.add_heading("Assets", 2)
    doc.add_paragraph("Key item", style="List Bullet")
    table = doc.add_table(rows=2, cols=2)
    for row, values in enumerate([["Asset", "Owner"], ["Database", "Platform"]]):
        for column, text in enumerate(values):
            table.cell(row, column).text = text
    doc.add_heading("Decisions", 1)
    doc.add_paragraph("Close")
    output = BytesIO()
    doc.save(output)
    return output.getvalue()
