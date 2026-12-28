import asyncio
import hashlib
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import aiofiles
from fastapi import HTTPException, UploadFile
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.ingestion.pipelines.parsing_pipeline import resolve_document
from app.ingestion.validators.file_validator import (
    ALLOWED_EXTENSIONS, MAX_FILE_SIZE, validate_file_signature, validate_upload,
)
from app.storage.ingestion_catalog import get_catalog
from app.storage.object_storage.factory import get_object_storage
from app.workers.notifications import wake_worker

STORAGE_DIR = Path("storage/documents")


async def save_document(upload: UploadFile) -> dict:
    temp_path = None
    try:
        extension = await validate_upload(upload)
        document_id = str(uuid4())
        object_key = f"{document_id}{extension}"
        file_size = 0
        digest = hashlib.sha256()
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=STORAGE_DIR, prefix=".upload_", suffix=".tmp", delete=False) as temp:
            temp_path = Path(temp.name)

        async with aiofiles.open(temp_path, "wb") as destination:
            while chunk := await upload.read(1024 * 1024):
                file_size += len(chunk)
                if file_size > MAX_FILE_SIZE:
                    raise HTTPException(413, "File exceeds the 50 MB upload limit")
                digest.update(chunk)
                await destination.write(chunk)

        if not file_size:
            raise HTTPException(400, "Empty files are not allowed")
        async with aiofiles.open(temp_path, "rb") as source:
            validate_file_signature(extension, await source.read(8192))

        document = {
            "document_id": document_id,
            "filename": Path(upload.filename).name,
            "file_type": extension.lstrip("."),
            "file_size": file_size,
            "sha256": digest.hexdigest(),
            "uploaded_at": datetime.now(timezone.utc),
            "object_key": object_key,
        }
        storage = get_object_storage()
        duplicate = False
        if settings.STORAGE_PROVIDER.lower() == "local":
            catalog = get_catalog()
            try:
                await catalog.initialize()
            except (SQLAlchemyError, OSError) as exc:
                raise HTTPException(503, "Ingestion catalog is unavailable") from exc
            storage_path = await storage.upload(temp_path, object_key)
            try:
                document, created = await catalog.register(document, auto_queue=settings.INGESTION_AUTO_QUEUE)
            except (SQLAlchemyError, OSError) as exc:
                # Publication may have committed before the connection failed.
                # The candidate is kept so successful catalog records stay readable.
                raise HTTPException(503, "Document registration could not be confirmed") from exc
            duplicate = not created
            if duplicate:
                stored_key = document["object_key"]
                if not await storage.exists(stored_key):
                    await storage.upload(temp_path, stored_key)
                await storage.delete(object_key)
                storage_path = str(Path(settings.LOCAL_STORAGE_PATH).resolve() / stored_key)
            if settings.INGESTION_AUTO_QUEUE:
                await wake_worker()
        else:
            # Preserve the original storage adapter path outside local ingestion.
            storage_path = await storage.upload(temp_path, object_key)
        return {**document, "storage_path": storage_path, "status": "uploaded", "duplicate": duplicate}
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        await upload.close()


def _legacy_record(document_id: str) -> dict:
    source_path = resolve_document(document_id)
    extension = source_path.suffix.lower()
    stats = source_path.stat()
    if extension not in ALLOWED_EXTENSIONS or not 0 < stats.st_size <= MAX_FILE_SIZE:
        raise HTTPException(422, "Legacy document has an unsupported format or size")
    with source_path.open("rb") as source:
        validate_file_signature(extension, source.read(8192))
        source.seek(0)
        checksum = hashlib.file_digest(source, "sha256").hexdigest()
    return {
        "document_id": document_id,
        "filename": source_path.name,
        "object_key": source_path.name,
        "file_type": extension.lstrip("."),
        "file_size": stats.st_size,
        "sha256": checksum,
        "uploaded_at": datetime.fromtimestamp(stats.st_mtime, tz=timezone.utc),
    }


async def register_existing_document(document_id: str) -> dict:
    """Adopt uploads saved before the document catalog existed."""
    record = await asyncio.to_thread(_legacy_record, document_id)
    document, _ = await get_catalog().register(record, auto_queue=False)
    return document
