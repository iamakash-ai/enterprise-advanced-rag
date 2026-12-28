from functools import cache
from pathlib import Path
from threading import Lock
from typing import Any

from docling.datamodel.backend_options import HTMLBackendOptions
from docling.datamodel.base_models import ConversionStatus, InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, HTMLFormatOption, PdfFormatOption
from docling.exceptions import ConversionError, SecurityError
from huggingface_hub.errors import HfHubHTTPError, LocalEntryNotFoundError

from app.ingestion.parsers.base import DocumentParser
from app.ingestion.parsers.office_parser import MAX_TABLE_CELLS
from app.ingestion.parsers.exceptions import DocumentParsingError, ParserUnavailableError
from app.schemas.parsed_document import (
    ParsedBlock,
    ParsedDocument,
)


_conversion_lock = Lock()


@cache
def _get_converter() -> DocumentConverter:
    return DocumentConverter(
        format_options={
            InputFormat.HTML: HTMLFormatOption(
                backend_options=HTMLBackendOptions(
                    fetch_images=False, enable_local_fetch=False, enable_remote_fetch=False,
                ),
            ),
            InputFormat.PDF: PdfFormatOption(
                pipeline_options=PdfPipelineOptions(
                    do_ocr=False,
                    document_timeout=120,
                    enable_remote_services=False,
                ),
            ),
        },
    )


class DoclingParser(DocumentParser):

    def parse(
        self,
        file_path: Path,
        document_id: str,
        filename: str,
    ) -> ParsedDocument:

        try:
            # Initialize and use the shared converter one document at a time.
            with _conversion_lock:
                result = _get_converter().convert(str(file_path))
        except (HfHubHTTPError, LocalEntryNotFoundError) as exc:
            raise ParserUnavailableError("Docling model assets are unavailable") from exc
        except (ConversionError, SecurityError) as exc:
            raise DocumentParsingError("Docling could not convert the document") from exc

        if result.status != ConversionStatus.SUCCESS:
            raise DocumentParsingError("Docling did not complete document conversion")

        document = result.document

        blocks = []
        extension = file_path.suffix.lower()
        has_pages = extension in {".pdf", ".pptx"}
        has_sections = extension != ".pdf"
        heading_stack: list[tuple[int, str]] = []
        table_count = 0
        sheet_name = None
        sheets = []

        for index, (item, _) in enumerate(document.iterate_items(with_groups=extension == ".xlsx")):
            label = getattr(item, "label", None)
            block_type = (
                getattr(label, "value", str(label))
                if label is not None
                else type(item).__name__
            )

            if extension == ".xlsx" and block_type == "sheet":
                sheet_name = item.name
                sheets.append(sheet_name)
                continue

            text = getattr(item, "text", "") or ""
            metadata: dict[str, Any] = {}
            if block_type == "table":
                try:
                    if item.data.num_rows * item.data.num_cols > MAX_TABLE_CELLS:
                        raise DocumentParsingError("Docling table exceeds the cell limit")
                    text = item.export_to_markdown(doc=document)
                    if has_sections:
                        table_count += 1
                        metadata = {
                            "table_number": table_count,
                            "row_count": item.data.num_rows,
                            "column_count": item.data.num_cols,
                            "rows": [[cell.text for cell in row] for row in item.data.grid],
                        }
                except (AttributeError, TypeError, ValueError) as exc:
                    if has_sections:
                        raise DocumentParsingError("Docling could not extract a document table") from exc
                    # PDF tables remain available in document-level Markdown.

            if not text.strip() and not metadata:
                continue
            if sheet_name is not None:
                metadata["sheet_name"] = sheet_name

            heading_level = None
            if has_sections and block_type == "title":
                heading_stack = [(0, text)]
            elif has_sections and block_type == "section_header":
                block_type = "heading"
                heading_level = item.level
                while heading_stack and heading_stack[-1][0] >= heading_level:
                    heading_stack.pop()
                heading_stack.append((heading_level, text))

            provenance = getattr(item, "prov", None)
            page_number = None

            if provenance and has_pages:
                page_number = getattr(
                    provenance[0],
                    "page_no",
                    None,
                )

            blocks.append(
                ParsedBlock(
                    block_id=f"{document_id}_{index}",
                    block_type=block_type,
                    text=text,
                    page_number=page_number,
                    heading_level=heading_level,
                    section_path=[sheet_name] if sheet_name else [heading for _, heading in heading_stack],
                    metadata=metadata,
                )
            )

        pages = getattr(document, "pages", None)
        page_count = len(pages) if pages and has_pages else None
        metadata = {"source_extension": extension, "block_count": len(blocks)}
        if has_sections:
            metadata["table_count"] = table_count

        if sheets:
            metadata["sheets"] = sheets

        return ParsedDocument(
            document_id=document_id,
            filename=filename,
            parser="docling",
            content=document.export_to_markdown(),
            blocks=blocks,
            page_count=page_count,
            metadata=metadata,
        )
