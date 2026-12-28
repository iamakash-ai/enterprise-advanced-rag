import asyncio
import logging
from pathlib import Path
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.ingestion.parsers.router import parse_file
from app.schemas.parsed_document import ParsedDocument
from app.storage.artifacts import write_text_atomic
from app.storage.ingestion_catalog import get_catalog

logger = logging.getLogger(__name__)
PARSED_DIR = Path("storage/parsed")


def resolve_document(document_id: str, object_key: str | None = None) -> Path:
    base = Path(settings.LOCAL_STORAGE_PATH).resolve()
    paths = [base / object_key] if object_key else list(base.glob(f"{document_id}.*"))
    matches = [path.resolve() for path in paths if path.is_file() and path.resolve().is_relative_to(base)]
    if not matches:
        raise FileNotFoundError("Document not found")
    if len(matches) != 1:
        raise ValueError("Multiple stored files found for document ID")
    return matches[0]


async def parse_document(document_id: UUID) -> ParsedDocument:
    identifier = str(document_id)
    try:
        record = await get_catalog().document(identifier)
    except (SQLAlchemyError, OSError):
        logger.warning("Document metadata unavailable; trying the legacy local file lookup")
        record = None
    file_path = await asyncio.to_thread(
        resolve_document, identifier, record["object_key"] if record else None
    )
    result = await asyncio.to_thread(
        parse_file, file_path, identifier, record["filename"] if record else file_path.name
    )
    await asyncio.to_thread(write_text_atomic, PARSED_DIR / f"{document_id}.json", result.model_dump_json(indent=2))
    return result
