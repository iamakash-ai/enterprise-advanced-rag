
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class DocumentUploadResponse(BaseModel):
    document_id: UUID
    filename: str
    file_type: str
    file_size: int
    storage_path: str
    sha256: str
    status: str
    uploaded_at: datetime
    duplicate: bool = False
