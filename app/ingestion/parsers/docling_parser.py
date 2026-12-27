from pathlib import Path

from docling.document_converter import DocumentConverter

from app.ingestion.parsers.base import DocumentParser
from app.schemas.parsed_document import (
    ParsedBlock,
    ParsedDocument,
)


class DoclingParser(DocumentParser):

    def __init__(self):
        # Reuse the converter instead of constructing
        # a new one for every document.
        self.converter = DocumentConverter()

    def parse(
        self,
        file_path: Path,
        document_id: str,
        filename: str,
    ) -> ParsedDocument:

        result = self.converter.convert(str(file_path))
        document = result.document

        content = document.export_to_markdown()
        blocks = []

        for index, (item, level) in enumerate(
            document.iterate_items()
        ):
            label = getattr(item, "label", None)
            block_type = (
                getattr(label, "value", str(label))
                if label is not None
                else type(item).__name__
            )

            text = getattr(item, "text", "") or ""

            if block_type == "table":
                try:
                    text = item.export_to_markdown(doc=document)
                except (AttributeError, TypeError, ValueError):
                    # Preserve the complete table in the
                    # document-level Markdown even if
                    # block-level export is unavailable.
                    pass

            if not text.strip():
                continue

            provenance = getattr(item, "prov", None)
            page_number = None

            if provenance:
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
                )
            )

        pages = getattr(document, "pages", None)
        page_count = len(pages) if pages else None

        return ParsedDocument(
            document_id=document_id,
            filename=filename,
            parser="docling",
            content=content,
            blocks=blocks,
            page_count=page_count,
            metadata={
                "source_extension": file_path.suffix.lower(),
                "block_count": len(blocks),
            },
        )
