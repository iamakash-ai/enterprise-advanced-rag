import asyncio
from pathlib import Path
from uuid import UUID

import aiofiles

# from app.ingestion.parsers.docling_parser import DoclingParser
from app.ingestion.parsers.pdf_parser import PDFParser
from app.ingestion.parsers.docx_parser import DOCXParser
from app.ingestion.parsers.exceptions import (
    ParserUnavailableError,
)
from app.ingestion.parsers.text_parser import TextParser
from app.schemas.parsed_document import ParsedDocument


DOCUMENTS_DIR = Path("storage/documents")
PARSED_DIR = Path("storage/parsed")

DOCLING_EXTENSIONS = {
    ".pdf", ".docx", ".pptx",
    ".xlsx", ".html", ".md",
}

TEXT_EXTENSIONS = {".txt"}

_docling_parser = None


def get_docling_parser():
    global _docling_parser

    if _docling_parser is None:
        _docling_parser = DoclingParser()

    return _docling_parser


# def parse_file(
#     file_path: Path,
#     document_id: str,
#     filename: str,
# ) -> ParsedDocument:

#     extension = file_path.suffix.lower()

#     if extension in TEXT_EXTENSIONS:
#         parser = TextParser()

#     elif extension in DOCLING_EXTENSIONS:
#         parser = get_docling_parser()

#     else:
#         raise ValueError(
#             f"Unsupported parser format: {extension}"
#         )

#     return parser.parse(
#         file_path=file_path,
#         document_id=document_id,
#         filename=filename,
#     )

def parse_file(
    file_path: Path,
    document_id: str,
    filename: str,
) -> ParsedDocument:

    extension = file_path.suffix.lower()

    if extension == ".pdf":

        parser = PDFParser()

    elif extension == ".txt":

        parser = TextParser()

    elif extension in {
        ".docx",
        ".pptx",
        ".xlsx",
        ".html",
        ".md",
    }:

        raise ParserUnavailableError(
            f"Parser for {extension} is not implemented yet"
        )

    else:

        raise ValueError(
            f"Unsupported parser format: {extension}"
        )

    return parser.parse(
        file_path=file_path,
        document_id=document_id,
        filename=filename,
    )

async def parse_document(
    document_id: UUID,
) -> ParsedDocument:

    DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
    PARSED_DIR.mkdir(parents=True, exist_ok=True)

    # UUID validation prevents arbitrary file paths.
    matches = [
        path for path in DOCUMENTS_DIR.glob(f"{document_id}.*")
        if path.is_file()
    ]

    if not matches:
        raise FileNotFoundError(
            f"Document {document_id} not found"
        )

    if len(matches) != 1:
        raise ValueError(
            "Multiple stored files found for document ID"
        )

    file_path = matches[0]

    # Docling performs blocking CPU-intensive work.
    # Run it outside the FastAPI event loop.
    result = await asyncio.to_thread(
        parse_file,
        file_path,
        str(document_id),
        file_path.name,
    )

    output_path = PARSED_DIR / f"{document_id}.json"
    temp_path = PARSED_DIR / f"{document_id}.json.tmp"

    try:
        async with aiofiles.open(
            temp_path,
            "w",
            encoding="utf-8",
        ) as output:
            await output.write(
                result.model_dump_json(indent=2)
            )

        # Replace only after successful JSON writing.
        temp_path.replace(output_path)

    finally:
        temp_path.unlink(missing_ok=True)

    return result
