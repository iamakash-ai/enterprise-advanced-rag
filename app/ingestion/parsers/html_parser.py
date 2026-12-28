from pathlib import Path

from app.ingestion.parsers.base import DocumentParser
from app.ingestion.parsers.office_parser import MAX_TABLE_CELLS, table_text
from app.ingestion.parsers.exceptions import DocumentParsingError
from app.schemas.parsed_document import ParsedBlock, ParsedDocument

_HEADINGS = {f"h{level}" for level in range(1, 7)}
_BLOCKS = _HEADINGS | {"p", "li", "table", "blockquote", "pre", "dt", "dd"}


class HTMLParser(DocumentParser):
    def parse(self, file_path: Path, document_id: str, filename: str) -> ParsedDocument:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(file_path.read_bytes(), "html.parser")
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        for node in reversed(soup.select("script, style, template, noscript, iframe, [hidden]")):
            node.decompose()

        body = soup.body or soup
        headings = []
        blocks = []
        for node in body.find_all(_BLOCKS):
            if node.find_parent(_BLOCKS) is not None:
                continue
            name = node.name
            level = int(name[1]) if name in _HEADINGS else None
            text = node.get_text(" ", strip=True)
            metadata = {}
            if name == "table":
                rows = [
                    [cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"], recursive=False)]
                    for row in node.find_all("tr") if row.find_parent("table") is node
                ]
                width = max(map(len, rows), default=0)
                if len(rows) * width > MAX_TABLE_CELLS:
                    raise DocumentParsingError("HTML table exceeds the cell limit")
                rows = [row + [""] * (width - len(row)) for row in rows]
                text = table_text(rows)
                metadata = {"rows": rows, "row_count": len(rows), "column_count": width}
            if not text:
                continue
            if level is not None:
                while headings and headings[-1][0] >= level:
                    headings.pop()
                headings.append((level, text))
            kind = "heading" if level else {"li": "list_item", "table": "table"}.get(name, "text")
            blocks.append(ParsedBlock(
                block_id=f"{document_id}_{len(blocks)}", block_type=kind, text=text,
                heading_level=level, section_path=[heading for _, heading in headings],
                metadata=metadata,
            ))

        content = "\n\n".join(block.text for block in blocks)
        if not blocks:
            if soup.head:
                soup.head.decompose()
            content = body.get_text(" ", strip=True)
            if content:
                blocks.append(ParsedBlock(block_id=f"{document_id}_0", block_type="text", text=content))
        return ParsedDocument(
            document_id=document_id, filename=filename, parser="beautifulsoup", content=content,
            blocks=blocks, metadata={"source_extension": ".html", "title": title},
        )
