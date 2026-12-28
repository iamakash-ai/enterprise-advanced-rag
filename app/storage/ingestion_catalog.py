"""Durable document metadata and fenced ingestion jobs."""
import asyncio
import re
import time
from datetime import datetime, timezone
from functools import cache
from typing import Any
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema

from app.core.config import settings

metadata = sa.MetaData()
documents = sa.Table(
    "documents", metadata,
    sa.Column("document_id", sa.String(36), primary_key=True),
    sa.Column("object_key", sa.String(80), nullable=False),
    sa.Column("filename", sa.Text, nullable=False),
    sa.Column("file_type", sa.String(8), nullable=False),
    sa.Column("file_size", sa.BigInteger, nullable=False),
    sa.Column("sha256", sa.String(64), nullable=False),
    sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
    sa.UniqueConstraint("file_type", "sha256"),
)
jobs = sa.Table(
    "ingestion_jobs", metadata,
    sa.Column("job_id", sa.String(36), primary_key=True),
    sa.Column("document_id", sa.ForeignKey("documents.document_id"), nullable=False, unique=True),
    sa.Column("status", sa.String(12), nullable=False),
    sa.Column("stage", sa.String(20), nullable=False),
    sa.Column("attempts", sa.Integer, nullable=False, default=0),
    sa.Column("token", sa.String(36)),
    sa.Column("lease_until", sa.Float),
    sa.Column("artifact", sa.String(36)),
    sa.Column("chunk_count", sa.Integer),
    sa.Column("error", sa.Text),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
)
sa.Index("ix_ingestion_jobs_status_updated", jobs.c.status, jobs.c.updated_at)

LEASE_SECONDS = 90
MAX_ATTEMPTS = 3


def now() -> datetime:
    return datetime.now(timezone.utc)


class IngestionCatalog:
    def __init__(self, url: str, schema: str):
        self.engine = create_async_engine(url, poolclass=NullPool)
        self.postgres = self.engine.dialect.name == "postgresql"
        self.schema = schema if self.postgres else None
        if self.schema:
            if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", self.schema):
                raise ValueError("Invalid ingestion schema name")
            self.engine = self.engine.execution_options(schema_translate_map={None: self.schema})
        self.insert = pg_insert if self.postgres else sqlite_insert
        self._initialized = False
        self._init_lock = asyncio.Lock()

    async def initialize(self) -> None:
        async with self._init_lock:
            if self._initialized:
                return
            async with self.engine.begin() as conn:
                if self.schema:
                    await conn.execute(sa.text("SELECT pg_advisory_xact_lock(248220604)"))
                    await conn.execute(CreateSchema(self.schema, if_not_exists=True))
                await conn.run_sync(metadata.create_all)
            self._initialized = True

    async def register(self, document: dict[str, Any], *, auto_queue: bool) -> tuple[dict, bool]:
        await self.initialize()
        async with self.engine.begin() as conn:
            added = await conn.execute(
                self.insert(documents).values(**document).on_conflict_do_nothing(
                    index_elements=["file_type", "sha256"]
                ).returning(documents.c.document_id)
            )
            created = added.scalar_one_or_none() is not None
            row = (await conn.execute(sa.select(documents).where(
                documents.c.file_type == document["file_type"],
                documents.c.sha256 == document["sha256"],
            ))).mappings().one()
            if auto_queue:
                await conn.execute(
                    self.insert(jobs).values(
                        job_id=str(uuid4()), document_id=row.document_id, status="queued",
                        stage="queued", updated_at=now(),
                    ).on_conflict_do_nothing(index_elements=["document_id"])
                )
            return dict(row), created

    async def document(self, document_id: str) -> dict | None:
        await self.initialize()
        async with self.engine.connect() as conn:
            row = (await conn.execute(
                sa.select(documents).where(documents.c.document_id == document_id)
            )).mappings().one_or_none()
            return dict(row) if row else None

    async def enqueue(self, document_id: str) -> dict | None:
        await self.initialize()
        async with self.engine.begin() as conn:
            exists = await conn.scalar(
                sa.select(documents.c.document_id).where(documents.c.document_id == document_id)
            )
            if exists is None:
                return None
            await conn.execute(self.insert(jobs).values(
                job_id=str(uuid4()), document_id=document_id, status="queued", stage="queued",
                updated_at=now(),
            ).on_conflict_do_nothing(index_elements=["document_id"]))
            await conn.execute(sa.update(jobs).where(
                jobs.c.document_id == document_id, jobs.c.status == "failed",
            ).values(status="queued", stage="queued", attempts=0, token=None, lease_until=None,
                     error=None, updated_at=now()))
            return dict((await conn.execute(
                sa.select(jobs).where(jobs.c.document_id == document_id)
            )).mappings().one())

    async def job(self, *, job_id: str | None = None, document_id: str | None = None) -> dict | None:
        await self.initialize()
        key = jobs.c.job_id == job_id if job_id else jobs.c.document_id == document_id
        async with self.engine.connect() as conn:
            row = (await conn.execute(sa.select(jobs).where(key))).mappings().one_or_none()
            return dict(row) if row else None

    async def claim(self) -> dict | None:
        await self.initialize()
        timestamp = time.time()
        expired = sa.and_(jobs.c.status == "running", jobs.c.lease_until < timestamp)
        eligible = sa.and_(jobs.c.attempts < MAX_ATTEMPTS, sa.or_(jobs.c.status == "queued", expired))
        async with self.engine.begin() as conn:
            await conn.execute(sa.update(jobs).where(expired, jobs.c.attempts >= MAX_ATTEMPTS).values(
                status="failed", stage="failed", error="Worker lease expired", token=None,
                lease_until=None, updated_at=now(),
            ))
            candidate = sa.select(jobs.c.job_id).where(eligible).order_by(
                jobs.c.updated_at, jobs.c.job_id
            ).limit(1)
            if self.postgres:
                candidate = candidate.with_for_update(skip_locked=True)
            row = (await conn.execute(sa.update(jobs).where(
                jobs.c.job_id == candidate.scalar_subquery(), eligible,
            ).values(
                status="running", stage="parsing", token=str(uuid4()),
                lease_until=timestamp + LEASE_SECONDS, attempts=jobs.c.attempts + 1, updated_at=now(),
            ).returning(jobs))).mappings().one_or_none()
            return dict(row) if row else None

    async def advance(self, job: dict, **values: Any) -> bool:
        if values.get("status") in {"ready", "failed"}:
            values.update(token=None, lease_until=None)
        else:
            values["lease_until"] = time.time() + LEASE_SECONDS
        async with self.engine.begin() as conn:
            result = await conn.execute(sa.update(jobs).where(
                jobs.c.job_id == job["job_id"], jobs.c.token == job["token"],
                jobs.c.status == "running", jobs.c.lease_until >= time.time(),
            ).values(updated_at=now(), **values).returning(jobs.c.job_id))
            return result.scalar_one_or_none() is not None


@cache
def _catalog(url: str, schema: str) -> IngestionCatalog:
    return IngestionCatalog(url, schema)


def get_catalog() -> IngestionCatalog:
    url = settings.INGESTION_DATABASE_URL or settings.DATABASE_URL
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return _catalog(url, settings.INGESTION_DB_SCHEMA)
