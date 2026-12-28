import asyncio
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.schemas.ingestion import ChunkPage, IngestionJob
from app.services.document_service import register_existing_document
from app.storage.ingestion_catalog import get_catalog
from app.workers.ingestion import CHUNKS, artifact_path
from app.workers.notifications import wake_worker

router = APIRouter(tags=["Ingestion"])


@router.post("/documents/{document_id}/process", response_model=IngestionJob, status_code=202)
async def process_document(document_id: UUID):
    if settings.STORAGE_PROVIDER.lower() != "local":
        raise HTTPException(503, "Background ingestion requires local storage")
    try:
        catalog = get_catalog()
        job = await catalog.enqueue(str(document_id))
        if job is None:
            document = await register_existing_document(str(document_id))
            job = await catalog.enqueue(document["document_id"])
    except FileNotFoundError as exc:
        raise HTTPException(404, "Document not found") from exc
    except ValueError as exc:
        raise HTTPException(422, "Document could not be registered") from exc
    except (SQLAlchemyError, OSError) as exc:
        raise HTTPException(503, "Ingestion catalog is unavailable") from exc
    if job is None:
        raise HTTPException(404, "Registered document not found")
    if job["status"] == "queued":
        await wake_worker()
    return job


@router.get("/jobs/{job_id}", response_model=IngestionJob)
async def get_job(job_id: UUID):
    try:
        job = await get_catalog().job(job_id=str(job_id))
    except (SQLAlchemyError, OSError) as exc:
        raise HTTPException(503, "Ingestion catalog is unavailable") from exc
    if job is None:
        raise HTTPException(404, "Ingestion job not found")
    return job


@router.get("/documents/{document_id}/chunks", response_model=ChunkPage)
async def get_chunks(
    document_id: UUID, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
):
    try:
        job = await get_catalog().job(document_id=str(document_id))
    except (SQLAlchemyError, OSError) as exc:
        raise HTTPException(503, "Ingestion catalog is unavailable") from exc
    if job is None:
        raise HTTPException(404, "Ingestion job not found")
    if job["status"] != "ready":
        raise HTTPException(409, "Document chunks are not ready")
    try:
        path = artifact_path("chunks", str(document_id), job["artifact"])
        chunks = await asyncio.to_thread(lambda: CHUNKS.validate_json(path.read_bytes()))
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Document chunk artifact is unavailable") from exc
    return ChunkPage(document_id=document_id, total=len(chunks), offset=offset, chunks=chunks[offset:offset + limit])
