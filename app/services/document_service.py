
import hashlib
import os
import tempfile

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import aiofiles

from fastapi import HTTPException, UploadFile
from app.storage.object_storage.factory import get_object_storage
from app.ingestion.validators.file_validator import (
    MAX_FILE_SIZE,
    validate_upload,
)

STORAGE_DIR = Path("storage/documents")


async def save_document(upload: UploadFile) -> dict:
    extension = await validate_upload(upload)

    document_id = uuid4()
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)

    stored_filename = f"{document_id}{extension}"
    file_path = STORAGE_DIR / stored_filename

    file_size = 0
    sha256 = hashlib.sha256()

    # Temporary file in the same directory allows atomic rename.
    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            dir=STORAGE_DIR,
            prefix=".upload_",
            suffix=".tmp",
            delete=False
        ) as temp_file:
            temp_path = Path(temp_file.name)

        async with aiofiles.open(temp_path, "wb") as destination:
            while True:
                chunk = await upload.read(1024 * 1024)

                if not chunk:
                    break

                file_size += len(chunk)

                if file_size > MAX_FILE_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="File exceeds the 50 MB upload limit"
                    )

                sha256.update(chunk)
                await destination.write(chunk)

        if file_size == 0:
            raise HTTPException(
                status_code=400,
                detail="Empty files are not allowed"
            )

        # Validate actual content after reading the file.
        with open(temp_path, "rb") as source:
            header = source.read(8192)

        from app.ingestion.validators.file_validator import (
            validate_file_signature,
        )

        validate_file_signature(extension, header)

        # Atomic rename within the same filesystem.
        storage = get_object_storage()

        object_key = f"{document_id}{extension}"

        storage_path = await storage.upload(
            source_path=temp_path,
            object_key=object_key
        )

        # Do not set temp_path = None here.
        # The finally block must delete the temporary file.

        return {
            "document_id": document_id,
            "filename": upload.filename,
            "file_type": extension.lstrip("."),
            "file_size": file_size,
            "storage_path": storage_path,
            "sha256": sha256.hexdigest(),
            "status": "uploaded",
            "uploaded_at": datetime.now(timezone.utc),
        }

    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink(missing_ok=True)

        await upload.close()
