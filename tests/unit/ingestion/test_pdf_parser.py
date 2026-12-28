import pytest

from pypdf import PdfWriter

from app.ingestion.parsers.pdf_parser import PDFParser

from app.ingestion.parsers.exceptions import (
    EncryptedDocumentError,
    DocumentParsingError,
)


def test_blank_pdf(tmp_path):

    file_path = tmp_path / "blank.pdf"

    writer = PdfWriter()

    writer.add_blank_page(
        width=595,
        height=842,
    )

    writer.add_metadata({
        "/Title": "Test PDF",
        "/Author": "Test Author",
    })

    writer.write(str(file_path))

    parser = PDFParser()

    result = parser.parse(
        file_path=file_path,
        document_id="test-001",
        filename="blank.pdf",
    )

    assert result.parser == "pypdf"
    assert result.page_count == 1
    assert result.content == ""
    assert result.blocks == []
    assert result.metadata["empty_pages"] == [1]
    assert result.metadata["ocr_required"] is True
    assert result.metadata["title"] == "Test PDF"
    assert result.metadata["author"] == "Test Author"


def test_missing_pdf(tmp_path):

    parser = PDFParser()

    with pytest.raises(FileNotFoundError):

        parser.parse(
            file_path=tmp_path / "missing.pdf",
            document_id="test-002",
            filename="missing.pdf",
        )


def test_encrypted_pdf(tmp_path):

    file_path = tmp_path / "encrypted.pdf"

    writer = PdfWriter()

    writer.add_blank_page(
        width=595,
        height=842,
    )

    writer.encrypt("test-password")

    writer.write(str(file_path))

    parser = PDFParser()

    with pytest.raises(EncryptedDocumentError):

        parser.parse(
            file_path=file_path,
            document_id="test-003",
            filename="encrypted.pdf",
        )


def test_corrupted_pdf(tmp_path):

    file_path = tmp_path / "corrupted.pdf"

    file_path.write_bytes(
        b"%PDF-1.7\nInvalid PDF content"
    )

    parser = PDFParser()

    with pytest.raises(DocumentParsingError):

        parser.parse(
            file_path=file_path,
            document_id="test-004",
            filename="corrupted.pdf",
        )