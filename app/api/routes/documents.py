
from fastapi import APIRouter, File, UploadFile, status

from app.schemas.document import DocumentUploadResponse
from app.services.document_service import save_document

router = APIRouter(
    prefix="/documents",
    tags=["Documents"]
)


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED
)
async def upload_document(
    file: UploadFile = File(...)
):
    result = await save_document(file)

    return DocumentUploadResponse(**result)
