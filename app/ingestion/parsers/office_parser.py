from collections.abc import Iterator
from pathlib import Path

from app.ingestion.parsers.base import DocumentParser
from app.ingestion.parsers.exceptions import DocumentParsingError
from app.schemas.parsed_document import ParsedBlock, ParsedDocument

MAX_TABLE_CELLS = 100_000


def table_text(rows: list[list[str]]) -> str:
    def line(row: list[str]) -> str:
        return "| " + " | ".join(cell.replace("|", "\\|").replace("\n", "<br>") for cell in row) + " |"

    if not rows or not rows[0]:
        return ""
    return "\n".join([line(rows[0]), line(["---"] * len(rows[0])), *(line(row) for row in rows[1:])])


class PPTXParser(DocumentParser):
    def parse(self, file_path: Path, document_id: str, filename: str) -> ParsedDocument:
        from zipfile import BadZipFile

        from pptx import Presentation
        from pptx.exc import PackageNotFoundError

        try:
            presentation = Presentation(str(file_path))
            blocks = [
                block
                for number, slide in enumerate(presentation.slides, 1)
                for block in self._slide_blocks(document_id, number, slide)
            ]
        except (BadZipFile, PackageNotFoundError, KeyError, SyntaxError, ValueError) as exc:
            raise DocumentParsingError("Invalid or corrupted PPTX document") from exc

        return ParsedDocument(
            document_id=document_id, filename=filename, parser="python-pptx",
            content="\n\n".join(block.text for block in blocks), blocks=blocks,
            page_count=len(presentation.slides),
            metadata={"source_extension": ".pptx", "slide_count": len(presentation.slides)},
        )

    def _slide_blocks(self, document_id: str, number: int, slide) -> Iterator[ParsedBlock]:
        title = slide.shapes.title
        title_id = title.shape_id if title is not None else None
        title_text = title.text.strip() if title is not None else ""
        section = [title_text] if title_text else []
        index = 0
        pending = iter(slide.shapes)
        stack = [pending]
        while stack:
            shape = next(stack[-1], None)
            if shape is None:
                stack.pop()
                continue
            if hasattr(shape, "shapes"):
                stack.append(iter(shape.shapes))
                continue
            if shape.has_table:
                table = shape.table
                if len(table.rows) * len(table.columns) > MAX_TABLE_CELLS:
                    raise DocumentParsingError("PPTX table exceeds the cell limit")
                rows = [[cell.text for cell in row.cells] for row in table.rows]
                yield ParsedBlock(
                    block_id=f"{document_id}_{number}_{index}", block_type="table",
                    text=table_text(rows), page_number=number, section_path=section,
                    metadata={"rows": rows, "row_count": len(rows), "column_count": len(table.columns)},
                )
                index += 1
            elif shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    text = paragraph.text.strip()
                    if text:
                        heading = shape.shape_id == title_id
                        yield ParsedBlock(
                            block_id=f"{document_id}_{number}_{index}",
                            block_type="heading" if heading else "text", text=text,
                            page_number=number, section_path=section,
                            heading_level=1 if heading else None,
                        )
                        index += 1


class XLSXParser(DocumentParser):
    def parse(self, file_path: Path, document_id: str, filename: str) -> ParsedDocument:
        from zipfile import BadZipFile

        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException

        blocks = []
        remaining = MAX_TABLE_CELLS
        try:
            workbook = load_workbook(file_path, read_only=True, data_only=True, keep_links=False)
            try:
                for sheet in workbook.worksheets:
                    # Streaming mode trusts the dimensions in workbook metadata by default.
                    sheet.reset_dimensions()
                    rows = []
                    for row in sheet.iter_rows(values_only=True):
                        remaining -= max(len(row), 1)
                        if remaining < 0:
                            raise DocumentParsingError("XLSX document exceeds the cell limit")
                        if any(value is not None for value in row):
                            rows.append(["" if value is None else str(value) for value in row])
                    if rows:
                        width = max(map(len, rows))
                        if width * len(rows) > MAX_TABLE_CELLS:
                            raise DocumentParsingError("XLSX sheet exceeds the table limit")
                        rows = [row + [""] * (width - len(row)) for row in rows]
                        blocks.append(ParsedBlock(
                            block_id=f"{document_id}_{len(blocks)}", block_type="table",
                            text=table_text(rows), section_path=[sheet.title],
                            metadata={
                                "sheet_name": sheet.title, "rows": rows,
                                "row_count": len(rows), "column_count": width,
                            },
                        ))
                sheets = workbook.sheetnames
            finally:
                workbook.close()
        except (BadZipFile, InvalidFileException, KeyError, SyntaxError, ValueError) as exc:
            raise DocumentParsingError("Invalid or corrupted XLSX document") from exc

        return ParsedDocument(
            document_id=document_id, filename=filename, parser="openpyxl",
            content="\n\n".join(f"## {block.section_path[0]}\n\n{block.text}" for block in blocks),
            blocks=blocks, metadata={"source_extension": ".xlsx", "sheets": sheets},
        )
