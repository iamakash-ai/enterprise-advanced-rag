import json
import os
from types import SimpleNamespace

import pytest

from app.ingestion.parsers import router
from app.ingestion.pipelines import parsing_pipeline


def upload_and_parse(client, filename, content, content_type):
    uploaded = client.post(
        "/api/v1/documents/upload", files={"file": (filename, content, content_type)}
    )
    assert uploaded.status_code == 201
    document_id = uploaded.json()["document_id"]
    return document_id, client.post(f"/api/v1/documents/{document_id}/parse")


def assert_persisted(document_id, response):
    artifact = parsing_pipeline.PARSED_DIR / f"{document_id}.json"
    assert json.loads(artifact.read_text(encoding="utf-8")) == response.json()


def test_native_pdf_and_text_api(client, parser_settings, pdf_bytes, monkeypatch):
    def unexpected_docling():
        pytest.fail("Docling should not load for native PDF or TXT")

    monkeypatch.setitem(router._PARSER_FACTORIES, "docling", unexpected_docling)
    parser_settings.PDF_PARSER = "pypdf"
    document_id, response = upload_and_parse(client, "document.pdf", pdf_bytes(), "application/pdf")
    assert response.status_code == 200
    assert response.json()["parser"] == "pypdf"
    assert response.json()["blocks"][0]["page_number"] == 1
    assert "Phase 2.5 PDF sample" in response.json()["content"]
    assert_persisted(document_id, response)

    document_id, response = upload_and_parse(client, "document.txt", b"local text", "text/plain")
    assert response.status_code == 200
    assert response.json()["parser"] == "text"
    assert response.json()["content"] == "local text"
    assert_persisted(document_id, response)


@pytest.mark.parametrize("fallback_enabled", [True, False])
def test_missing_docling_model(client, parser_settings, pdf_bytes, monkeypatch, fallback_enabled):
    from huggingface_hub.errors import LocalEntryNotFoundError

    from app.ingestion.parsers import docling_parser

    class MissingModelConverter:
        def convert(self, source):
            raise LocalEntryNotFoundError("uncached fixture model")

    monkeypatch.setattr(docling_parser, "_get_converter", MissingModelConverter)
    parser_settings.PARSER_FALLBACK_ENABLED = fallback_enabled
    document_id, response = upload_and_parse(client, "document.pdf", pdf_bytes(), "application/pdf")

    if fallback_enabled:
        assert response.status_code == 200
        assert response.json()["parser"] == "pypdf"
        assert response.json()["metadata"]["parser_fallback"] == {
            "from": "docling",
            "to": "pypdf",
            "reason": "Docling model assets are unavailable",
        }
        assert_persisted(document_id, response)
    else:
        assert response.status_code == 503
        assert not (parsing_pipeline.PARSED_DIR / f"{document_id}.json").exists()


@pytest.mark.parametrize("provider", ["docling", "pypdf"])
@pytest.mark.parametrize("invalid_document", ["encrypted", "corrupt"])
def test_invalid_pdf_rejected_before_extraction(
    client, parser_settings, pdf_bytes, monkeypatch, provider, invalid_document
):
    def unexpected_docling():
        pytest.fail("Docling should not load for an invalid PDF")

    monkeypatch.setitem(router._PARSER_FACTORIES, "docling", unexpected_docling)
    parser_settings.PDF_PARSER = provider
    content = pdf_bytes(encrypted=True) if invalid_document == "encrypted" else b"%PDF-1.7\ncorrupt"

    document_id, response = upload_and_parse(client, "invalid.pdf", content, "application/pdf")
    assert response.status_code == 422
    expected = "Encrypted" if invalid_document == "encrypted" else "Invalid or corrupted"
    assert expected in response.json()["detail"]
    assert not (parsing_pipeline.PARSED_DIR / f"{document_id}.json").exists()


def test_partial_docling_conversion_is_not_persisted_or_downgraded(
    client, pdf_bytes, monkeypatch
):
    from docling.datamodel.base_models import ConversionStatus

    from app.ingestion.parsers import docling_parser

    class PartialConverter:
        def convert(self, source):
            return SimpleNamespace(status=ConversionStatus.PARTIAL_SUCCESS)

    monkeypatch.setattr(docling_parser, "_get_converter", PartialConverter)
    document_id, response = upload_and_parse(client, "document.pdf", pdf_bytes(), "application/pdf")

    assert response.status_code == 422
    assert not (parsing_pipeline.PARSED_DIR / f"{document_id}.json").exists()


@pytest.mark.skipif(
    os.getenv("RUN_DOCLING_PDF_SMOKE") != "1",
    reason="requires local Docling PDF model assets",
)
def test_real_docling_pdf_offline(client, parser_settings, pdf_bytes):
    from huggingface_hub.constants import HF_HUB_OFFLINE

    assert HF_HUB_OFFLINE, "Run the model-backed smoke test with HF_HUB_OFFLINE=1"
    parser_settings.PARSER_FALLBACK_ENABLED = False
    document_id, response = upload_and_parse(client, "document.pdf", pdf_bytes(), "application/pdf")

    assert response.status_code == 200
    body = response.json()
    assert body["parser"] == "docling"
    assert body["page_count"] == 1
    assert "Phase 2.5 PDF sample" in body["content"]
    assert any(
        block["page_number"] == 1 and "Phase 2.5 PDF sample" in block["text"]
        for block in body["blocks"]
    )
    assert_persisted(document_id, response)



@pytest.mark.skipif(
    os.getenv("RUN_DOCLING_PDF_SMOKE") != "1",
    reason="requires local Docling PDF model assets",
)
def test_layout_pdf_with_two_columns_and_grid(client):
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import ContentStream, DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
    })
    commands = []
    for x, lines in (
        (58, ("Left column overview", "Supplies checked weekly.", "Keep the stock record.")),
        (324, ("Right column status", "Audit reports monthly.", "Archive each result.")),
    ):
        for row, text in enumerate(lines):
            commands.append(f"BT /F1 13 Tf {x} {710 - row * 22} Td ({text}) Tj ET")
    for y in (510, 488, 466, 444):
        commands.append(f"58 {y} m 548 {y} l S")
    for x in (58, 303, 548):
        commands.append(f"{x} 444 m {x} 510 l S")
    for row, values in enumerate((("Asset", "Amount"), ("Widgets", "24"), ("Spares", "12"))):
        for x, text in zip((70, 315), values):
            commands.append(f"BT /F1 13 Tf {x} {495 - row * 22} Td ({text}) Tj ET")
    stream = DecodedStreamObject()
    stream.set_data("\n".join(commands).encode("ascii"))
    page.replace_contents(ContentStream(stream, writer))
    data = BytesIO()
    writer.write(data)

    document_id, response = upload_and_parse(client, "layout.pdf", data.getvalue(), "application/pdf")
    assert response.status_code == 200, response.json()
    result = response.json()
    assert result["parser"] == "docling"
    assert all(text in result["content"] for text in ("Left column overview", "Right column status", "Widgets"))
    assert any(block["block_type"] == "table" and block["page_number"] == 1 for block in result["blocks"])
    assert_persisted(document_id, response)
