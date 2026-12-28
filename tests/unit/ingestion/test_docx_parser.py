from io import BytesIO
from zipfile import ZipFile

import pytest

from app.ingestion.parsers import router
from app.ingestion.parsers.exceptions import DocumentParsingError
from app.ingestion.validators import docx_validator
from app.schemas.parsed_document import ParsedDocument


@pytest.mark.parametrize(
    ("default_provider", "override", "expected"),
    [
        ("docling", "default", "docling"),
        ("native", "default", "python-docx"),
        ("docling", "python-docx", "python-docx"),
        ("native", "docling", "docling"),
    ],
)
def test_docx_provider_precedence(parser_settings, default_provider, override, expected):
    parser_settings.PARSER_PROVIDER = default_provider
    parser_settings.DOCX_PARSER = override

    assert router._select_parser(".docx") == expected


def test_existing_artifact_loads_with_new_block_defaults():
    old_artifact = {
        "document_id": "existing",
        "filename": "existing.pdf",
        "parser": "pypdf",
        "content": "Stored before DOCX support",
        "blocks": [{"block_id": "existing_0", "block_type": "text", "text": "Stored", "page_number": 1}],
    }

    block = ParsedDocument.model_validate(old_artifact).blocks[0]
    assert block.page_number == 1
    assert block.heading_level is None
    assert block.section_path == []
    assert block.metadata == {}


@pytest.mark.parametrize("limit", ["MAX_ARCHIVE_MEMBERS", "MAX_EXPANDED_BYTES", "MAX_MEMBER_BYTES"])
def test_docx_expansion_limit(tmp_path, monkeypatch, docx_bytes, limit):
    path = tmp_path / "document.docx"
    path.write_bytes(docx_bytes)
    monkeypatch.setattr(docx_validator, limit, 1)

    with pytest.raises(DocumentParsingError, match="expansion limits"):
        docx_validator.validate_docx(path)



@pytest.mark.parametrize(
    ("rewrite", "error"),
    [
        ("mislabelled", "Package does not contain a Word DOCX"),
        ("dtd", "Invalid or corrupted DOCX package"),
    ],
)
def test_docx_manifest_checks(tmp_path, docx_bytes, rewrite, error):
    path = tmp_path / "document.docx"

    with ZipFile(BytesIO(docx_bytes)) as original, ZipFile(path, "w") as modified:
        for member in original.namelist():
            data = original.read(member)
            if member == "[Content_Types].xml":
                if rewrite == "mislabelled":
                    data = data.replace(b"wordprocessingml.document.main+xml", b"wrong.main+xml")
                else:
                    declaration, remainder = data.split(b"?>", 1)
                    data = declaration + b"?><!DOCTYPE Types>" + remainder
            modified.writestr(member, data)

    with pytest.raises(DocumentParsingError, match=error):
        docx_validator.validate_docx(path)
