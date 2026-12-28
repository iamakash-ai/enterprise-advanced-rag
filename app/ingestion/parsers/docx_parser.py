import logging
import re

from pathlib import Path
from zipfile import BadZipFile
from zlib import error as ZlibError

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.ingestion.parsers.base import DocumentParser

from app.ingestion.parsers.exceptions import (
    DocumentParsingError,
)

from app.schemas.parsed_document import (
    ParsedBlock,
    ParsedDocument,
)


logger = logging.getLogger(__name__)


class DOCXParser(DocumentParser):

    @staticmethod
    def _get_heading_level(
        paragraph: Paragraph,
    ) -> int | None:

        style_name = (
            paragraph.style.name
            if paragraph.style
            else ""
        )

        match = re.fullmatch(
            r"Heading\s+([1-9])",
            style_name,
            flags=re.IGNORECASE,
        )

        if match:
            return int(match.group(1))

        return None

    @staticmethod
    def _is_list_item(
        paragraph: Paragraph,
    ) -> bool:

        style_name = (
            paragraph.style.name.lower()
            if paragraph.style
            else ""
        )

        if style_name.startswith("list"):
            return True

        properties = paragraph._p.pPr

        return (
            properties is not None
            and properties.numPr is not None
        )

    @staticmethod
    def _escape_table_cell(text: str) -> str:

        return (
            text.strip()
            .replace("\\", "\\\\")
            .replace("|", "\\|")
            .replace("\n", "<br>")
        )

    def _table_to_markdown(
        self,
        table: Table,
    ) -> tuple[str, list[list[str]]]:

        rows = [
            [cell.text.strip() for cell in row.cells]
            for row in table.rows
        ]

        if not rows:
            return "", []

        column_count = max(
            len(row) for row in rows
        )

        if column_count == 0:
            return "", rows

        normalized_rows = [
            row + [""] * (column_count - len(row))
            for row in rows
        ]

        escaped_rows = [
            [
                self._escape_table_cell(cell)
                for cell in row
            ]
            for row in normalized_rows
        ]

        markdown_rows = [
            "| " + " | ".join(escaped_rows[0]) + " |",
            "| " + " | ".join(
                ["---"] * column_count
            ) + " |",
        ]

        for row in escaped_rows[1:]:

            markdown_rows.append(
                "| " + " | ".join(row) + " |"
            )

        return "\n".join(markdown_rows), rows

    def parse(
        self,
        file_path: Path,
        document_id: str,
        filename: str,
    ) -> ParsedDocument:

        logger.info(
            "Starting DOCX parsing: %s",
            document_id,
        )

        if not file_path.is_file():
            raise FileNotFoundError(file_path)

        try:

            document = Document(str(file_path))

        except (
            PackageNotFoundError,
            BadZipFile,
            EOFError,
            KeyError,
            SyntaxError,
            ValueError,
            ZlibError,
        ) as exc:

            raise DocumentParsingError(
                "Invalid or corrupted DOCX document"
            ) from exc

        blocks = []
        content_parts = []

        heading_stack: list[tuple[int, str]] = []

        paragraph_count = 0
        heading_count = 0
        table_count = 0
        list_item_count = 0

        for element in document.element.body:

            # Process paragraphs and headings
            if element.tag == qn("w:p"):

                paragraph = Paragraph(
                    element,
                    document,
                )

                text = paragraph.text.strip()

                if not text:
                    continue

                paragraph_count += 1

                heading_level = (
                    self._get_heading_level(paragraph)
                )

                style_name = (
                    paragraph.style.name
                    if paragraph.style
                    else ""
                )

                if style_name.lower() == "title":

                    block_type = "title"

                    heading_stack.clear()
                    heading_stack.append((0, text))

                    markdown_text = f"# {text}"

                elif heading_level is not None:

                    block_type = "heading"

                    heading_count += 1

                    while (
                        heading_stack
                        and heading_stack[-1][0]
                        >= heading_level
                    ):
                        heading_stack.pop()

                    heading_stack.append(
                        (heading_level, text)
                    )

                    markdown_text = (
                        f"{'#' * min(heading_level, 6)} {text}"
                    )

                elif self._is_list_item(paragraph):

                    block_type = "list_item"

                    list_item_count += 1

                    markdown_text = f"- {text}"

                else:

                    block_type = "text"

                    markdown_text = text

                section_path = [
                    heading_text
                    for _, heading_text in heading_stack
                ]

                blocks.append(
                    ParsedBlock(
                        block_id=(
                            f"{document_id}_block_{len(blocks)}"
                        ),
                        block_type=block_type,
                        text=text,
                        heading_level=heading_level,
                        section_path=section_path,
                        metadata={
                            "style": style_name,
                        },
                    )
                )

                content_parts.append(markdown_text)

            # Process tables
            elif element.tag == qn("w:tbl"):

                table = Table(
                    element,
                    document,
                )

                markdown_text, rows = (
                    self._table_to_markdown(table)
                )

                if not markdown_text:
                    continue

                table_count += 1

                blocks.append(
                    ParsedBlock(
                        block_id=(
                            f"{document_id}_block_{len(blocks)}"
                        ),
                        block_type="table",
                        text=markdown_text,
                        section_path=[
                            text
                            for _, text in heading_stack
                        ],
                        metadata={
                            "table_number": table_count,
                            "row_count": len(rows),
                            "column_count": max(
                                len(row) for row in rows
                            ),
                            "rows": rows,
                        },
                    )
                )

                content_parts.append(markdown_text)

        properties = document.core_properties

        metadata = {
            "source_extension": ".docx",
            "title": properties.title or "",
            "author": properties.author or "",
            "subject": properties.subject or "",
            "keywords": properties.keywords or "",
            "category": properties.category or "",
            "created": (
                properties.created.isoformat()
                if properties.created
                else None
            ),
            "modified": (
                properties.modified.isoformat()
                if properties.modified
                else None
            ),
            "paragraph_count": paragraph_count,
            "heading_count": heading_count,
            "table_count": table_count,
            "list_item_count": list_item_count,
            "block_count": len(blocks),
            "table_extraction": True,
            "layout_extraction": False,
            "ocr_required": None,
        }

        logger.info(
            "DOCX parsing completed: "
            "document_id=%s, blocks=%s, tables=%s",
            document_id,
            len(blocks),
            table_count,
        )

        return ParsedDocument(
            document_id=document_id,
            filename=filename,
            parser="python-docx",
            content="\n\n".join(content_parts),
            blocks=blocks,
            page_count=None,
            metadata=metadata,
        )