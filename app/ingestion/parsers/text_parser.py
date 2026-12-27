
from pathlib import Path

from app.ingestion.parsers.base import DocumentParser
from app.schemas.parsed_document import (
    ParsedBlock,
    ParsedDocument,
)


class TextParser(DocumentParser):

    def parse(
        self,
        file_path: Path,
        document_id: str,
        filename: str,
    ) -> ParsedDocument:

        content = file_path.read_text(encoding="utf-8-sig")

        return ParsedDocument(
            document_id=document_id,
            filename=filename,
            parser="text",
            content=content,
            blocks=[
                ParsedBlock(
                    block_id=f"{document_id}_0",
                    block_type="text",
                    text=content,
                )
            ] if content.strip() else [],
            metadata={
                "source_extension": file_path.suffix.lower(),
            },
        )
