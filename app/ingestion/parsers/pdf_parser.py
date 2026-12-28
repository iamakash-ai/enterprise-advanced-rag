import logging

from pathlib import Path
from typing import BinaryIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.ingestion.parsers.base import DocumentParser
from app.ingestion.parsers.exceptions import (
    DocumentParsingError,
    EncryptedDocumentError,
)
from app.schemas.parsed_document import (
    ParsedBlock,
    ParsedDocument,
)


logger = logging.getLogger(__name__)
MAX_PDF_PAGES = 500


def _open_unencrypted_pdf(pdf_file: BinaryIO) -> PdfReader:
    try:
        reader = PdfReader(pdf_file, strict=False)
    except PdfReadError as exc:
        raise DocumentParsingError("Invalid or corrupted PDF document") from exc

    if reader.is_encrypted:
        raise EncryptedDocumentError("Encrypted PDFs are not supported")

    if len(reader.pages) > MAX_PDF_PAGES:
        raise DocumentParsingError("PDF exceeds the page limit")

    return reader


def validate_pdf(file_path: Path) -> None:
    with file_path.open("rb") as pdf_file:
        _open_unencrypted_pdf(pdf_file)


class PDFParser(DocumentParser):

    def parse(
        self,
        file_path: Path,
        document_id: str,
        filename: str,
    ) -> ParsedDocument:

        logger.info(
            "Starting PDF parsing: %s",
            document_id,
        )

        if not file_path.is_file():
            raise FileNotFoundError(file_path)

        try:
            with file_path.open("rb") as pdf_file:

                reader = _open_unencrypted_pdf(pdf_file)

                blocks = []
                content_parts = []
                empty_pages = []

                page_count = len(reader.pages)

                for page_number, page in enumerate(
                    reader.pages,
                    start=1,
                ):

                    text = page.extract_text() or ""
                    text = text.strip()

                    if not text:
                        empty_pages.append(page_number)
                        continue

                    content_parts.append(text)

                    blocks.append(
                        ParsedBlock(
                            block_id=(
                                f"{document_id}_page_{page_number}"
                            ),
                            block_type="text",
                            text=text,
                            page_number=page_number,
                        )
                    )

                pdf_metadata = reader.metadata or {}

                metadata = {
                    "source_extension": ".pdf",
                    "title": str(
                        pdf_metadata.get("/Title") or ""
                    ),
                    "author": str(
                        pdf_metadata.get("/Author") or ""
                    ),
                    "subject": str(
                        pdf_metadata.get("/Subject") or ""
                    ),
                    "creator": str(
                        pdf_metadata.get("/Creator") or ""
                    ),
                    "producer": str(
                        pdf_metadata.get("/Producer") or ""
                    ),
                    "creation_date": str(
                        pdf_metadata.get("/CreationDate") or ""
                    ),
                    "block_count": len(blocks),
                    "total_pages": page_count,
                    "text_pages": page_count - len(empty_pages),
                    "empty_pages": empty_pages,
                    "ocr_required": bool(empty_pages),
                    "table_extraction": False,
                    "layout_extraction": False,
                }

                result = ParsedDocument(
                    document_id=document_id,
                    filename=filename,
                    parser="pypdf",
                    content="\n\n".join(content_parts),
                    blocks=blocks,
                    page_count=page_count,
                    metadata=metadata,
                )

                logger.info(
                    "PDF parsing completed: "
                    "document_id=%s, pages=%s, blocks=%s",
                    document_id,
                    page_count,
                    len(blocks),
                )

                return result

        except PdfReadError as exc:

            logger.exception(
                "Invalid or unreadable PDF: %s",
                document_id,
            )

            raise DocumentParsingError(
                "Invalid or corrupted PDF document"
            ) from exc