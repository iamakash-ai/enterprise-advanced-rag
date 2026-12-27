
from pathlib import Path
from fastapi import HTTPException, UploadFile

MAX_FILE_SIZE = 50 * 1024 * 1024

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".pptx",
    ".xlsx",
    ".txt",
    ".md",
    ".html",
}

# Basic format signatures.
SIGNATURES = {
    ".pdf": [b"%PDF-"],
    ".docx": [b"PK\x03\x04"],
    ".pptx": [b"PK\x03\x04"],
    ".xlsx": [b"PK\x03\x04"],
}

CONTENT_TYPES = {
    ".pdf": {"application/pdf"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/octet-stream",
    },
    ".pptx": {
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/octet-stream",
    },
    ".xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/octet-stream",
    },
    ".txt": {"text/plain", "application/octet-stream"},
    ".md": {"text/markdown", "text/plain", "application/octet-stream"},
    ".html": {"text/html", "application/octet-stream"},
}


def validate_file_extension(filename: str) -> str:
    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail="Unsupported file format"
        )

    return extension


def validate_content_type(
    extension: str,
    content_type: str | None
):
    if not content_type:
        raise HTTPException(
            status_code=415,
            detail="Content type is missing"
        )

    allowed = CONTENT_TYPES[extension]

    if content_type.lower() not in allowed:
        raise HTTPException(
            status_code=415,
            detail="File content type does not match the extension"
        )


def validate_file_signature(
    extension: str,
    header: bytes
):
    signatures = SIGNATURES.get(extension)

    if signatures:
        if not any(header.startswith(sig) for sig in signatures):
            raise HTTPException(
                status_code=415,
                detail="Invalid file signature"
            )

    elif extension in {".txt", ".md", ".html"}:
        # Basic text-format validation.
        if b"\x00" in header:
            raise HTTPException(
                status_code=415,
                detail="Binary content is not allowed for this format"
            )


async def validate_upload(upload: UploadFile) -> str:
    if not upload.filename:
        raise HTTPException(
            status_code=400,
            detail="Filename is required"
        )

    extension = validate_file_extension(upload.filename)

    validate_content_type(
        extension,
        upload.content_type
    )

    return extension
