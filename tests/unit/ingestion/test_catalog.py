import asyncio
import time
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app.storage.ingestion_catalog import IngestionCatalog, jobs, now


@pytest.mark.asyncio
async def test_concurrent_claim_and_lease_fencing(tmp_path):
    catalog = IngestionCatalog(f"sqlite+aiosqlite:///{tmp_path / 'catalog.db'}", "unused")
    document_id = str(uuid4())
    await catalog.register({
        "document_id": document_id, "object_key": f"{document_id}.txt", "filename": "test.txt",
        "file_type": "txt", "file_size": 8, "sha256": "0" * 64, "uploaded_at": now(),
    }, auto_queue=True)

    attempts = await asyncio.gather(catalog.claim(), catalog.claim())
    assert sum(attempt is not None for attempt in attempts) == 1
    first = next(attempt for attempt in attempts if attempt is not None)
    async with catalog.engine.begin() as conn:
        await conn.execute(sa.update(jobs).where(jobs.c.job_id == first["job_id"]).values(
            lease_until=time.time() - 1
        ))

    assert not await catalog.advance(first, stage="chunking")
    second = await catalog.claim()
    assert second["token"] != first["token"] and second["attempts"] == 2
    assert not await catalog.advance(first, status="ready", stage="ready")
    assert await catalog.advance(second, status="ready", stage="ready", chunk_count=2)
    assert (await catalog.job(job_id=first["job_id"]))["chunk_count"] == 2
