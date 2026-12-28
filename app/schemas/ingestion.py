from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class IngestionJob(BaseModel):
    job_id: UUID
    document_id: UUID
    status: Literal["queued", "running", "ready", "failed"]
    stage: str
    attempts: int
    chunk_count: int | None = None
    error: str | None = None
    updated_at: datetime


class DocumentChunk(BaseModel):
    chunk_id: str
    document_id: UUID
    position: int
    text: str
    source_block_ids: list[str] = Field(default_factory=list)
    page_numbers: list[int] = Field(default_factory=list)
    section_path: list[str] = Field(default_factory=list)
    source_sha256: str
    parser: str


class ChunkPage(BaseModel):
    document_id: UUID
    total: int
    offset: int
    chunks: list[DocumentChunk]
