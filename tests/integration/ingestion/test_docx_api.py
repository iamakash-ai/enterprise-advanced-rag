import json
from io import BytesIO
from zipfile import ZipFile

import pytest

from app.ingestion.parsers import router
from app.ingestion.parsers.exceptions import DocumentParsingError
from app.ingestion.pipelines import parsing_pipeline

_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def upload_and_parse(client, content):
    uploaded = client.post(
        "/api/v1/documents/upload", files={"file": ("document.docx", content, _MIME)}
    )
    assert uploaded.status_code == 201
    document_id = uploaded.json()["document_id"]
    result = client.post(f"/api/v1/documents/{document_id}/parse")
    return result, parsing_pipeline.PARSED_DIR / f"{document_id}.json"


@pytest.mark.parametrize("provider", ["docling", "python-docx"])
def test_docx_structure_through_api(client, parser_settings, docx_bytes, provider):
    parser_settings.PARSER_FALLBACK_ENABLED = False
    if provider == "python-docx":
        parser_settings.DOCX_PARSER = provider

    result, artifact = upload_and_parse(client, docx_bytes)
    assert result.status_code == 200, result.json()
    body = result.json()
    assert body["parser"] == provider
    assert body["page_count"] is None
    assert body["metadata"]["table_count"] == 1

    title, scope, intro, assets, bullet, table, decisions, closing = body["blocks"]
    assert [block["block_type"] for block in body["blocks"]] == [
        "title", "heading", "text", "heading", "list_item", "table", "heading", "text"
    ]
    assert all(block["page_number"] is None for block in body["blocks"])
    assert title["section_path"] == ["Briefing"]
    assert scope["heading_level"] == 1
    assert intro["section_path"] == ["Briefing", "Scope"]
    assert assets["heading_level"] == 2
    section = ["Briefing", "Scope", "Assets"]
    assert bullet["section_path"] == table["section_path"] == section
    assert table["metadata"] == {
        "table_number": 1,
        "row_count": 2,
        "column_count": 2,
        "rows": [["Asset", "Owner"], ["Database", "Platform"]],
    }
    assert decisions["heading_level"] == 1
    assert closing["section_path"] == ["Briefing", "Decisions"]
    assert json.loads(artifact.read_text(encoding="utf-8")) == body


@pytest.mark.parametrize("fallback_enabled", [True, False])
def test_docx_availability_fallback(client, parser_settings, docx_bytes, monkeypatch, fallback_enabled):
    def missing_docling():
        raise ImportError("test-only dependency details")

    monkeypatch.setitem(router._PARSER_FACTORIES, "docling", missing_docling)
    parser_settings.PARSER_FALLBACK_ENABLED = fallback_enabled
    result, artifact = upload_and_parse(client, docx_bytes)

    if fallback_enabled:
        assert result.status_code == 200
        body = result.json()
        assert body["parser"] == "python-docx"
        assert body["metadata"]["parser_fallback"] == {
            "from": "docling",
            "to": "python-docx",
            "reason": "Parser dependencies unavailable for docling",
        }
        assert json.loads(artifact.read_text(encoding="utf-8")) == body
    else:
        assert result.status_code == 503
        assert not artifact.exists()


@pytest.mark.parametrize("provider", ["docling", "python-docx"])
@pytest.mark.parametrize("package_type", ["broken_zip", "unrelated_zip"])
def test_invalid_docx_package_rejected_before_loading_provider(
    client, parser_settings, monkeypatch, provider, package_type
):
    def unexpected_provider():
        pytest.fail("Provider must not load for a rejected DOCX package")

    parser_settings.DOCX_PARSER = provider
    monkeypatch.setitem(router._PARSER_FACTORIES, provider, unexpected_provider)
    if package_type == "broken_zip":
        content = b"PK\x03\x04broken"
    else:
        payload = BytesIO()
        with ZipFile(payload, "w") as archive:
            archive.writestr("data.txt", "Unrelated archive")
        content = payload.getvalue()

    result, artifact = upload_and_parse(client, content)

    assert result.status_code == 422
    assert not artifact.exists()


def test_docx_conversion_error_does_not_fall_back(client, docx_bytes, monkeypatch):
    class FailedDocling:
        def parse(self, *args):
            raise DocumentParsingError("DOCX conversion failed")

    def unexpected_fallback():
        pytest.fail("Corrupt DOCX cannot fall back")

    monkeypatch.setitem(router._PARSER_FACTORIES, "docling", FailedDocling)
    monkeypatch.setitem(router._PARSER_FACTORIES, "python-docx", unexpected_fallback)
    result, artifact = upload_and_parse(client, docx_bytes)

    assert result.status_code == 422
    assert not artifact.exists()



@pytest.mark.parametrize("provider", ["docling", "python-docx"])
def test_malformed_document_xml_is_rejected(client, parser_settings, docx_bytes, provider):
    parser_settings.DOCX_PARSER = provider
    payload = BytesIO()
    with ZipFile(BytesIO(docx_bytes)) as original, ZipFile(payload, "w") as malformed:
        for member in original.namelist():
            content = b"<broken" if member == "word/document.xml" else original.read(member)
            malformed.writestr(member, content)

    result, artifact = upload_and_parse(client, payload.getvalue())

    assert result.status_code == 422, result.json()
    assert not artifact.exists()
