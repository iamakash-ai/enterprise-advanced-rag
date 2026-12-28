"""Run with python -m app.workers.ingestion."""
import argparse
import asyncio
from hashlib import file_digest
import logging
from pathlib import Path

from pydantic import TypeAdapter
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.ingestion.chunkers.structure import chunk_document
from app.ingestion.ocr import enrich_scanned_pdf
from app.ingestion.parsers.exceptions import DocumentParsingError
from app.ingestion.parsers.router import parse_file
from app.ingestion.pipelines.parsing_pipeline import resolve_document
from app.ingestion.preprocessors.normalize import extraction_quality, preprocess
from app.schemas.ingestion import DocumentChunk
from app.storage.artifacts import write_text_atomic
from app.storage.ingestion_catalog import LEASE_SECONDS, IngestionCatalog, get_catalog
from app.workers.notifications import wait_for_work

logger = logging.getLogger(__name__)
CHUNKS = TypeAdapter(list[DocumentChunk])


def artifact_path(kind: str, document_id: str, token: str) -> Path:
    return Path(settings.INGESTION_ARTIFACT_ROOT) / kind / document_id / f"{token}.json"


class LeaseLost(Exception):
    pass


async def _stage(catalog: IngestionCatalog, job: dict, stage: str) -> None:
    if not await catalog.advance(job, stage=stage):
        raise LeaseLost


async def _heartbeat(catalog: IngestionCatalog, job: dict, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=LEASE_SECONDS / 3)
        except TimeoutError:
            try:
                if not await catalog.advance(job):
                    return
            except (SQLAlchemyError, OSError):
                logger.warning("Could not refresh worker lease for job %s", job["job_id"])


def _verify_checksum(path: Path, expected: str) -> None:
    with path.open("rb") as source:
        if file_digest(source, "sha256").hexdigest() != expected:
            raise DocumentParsingError("Stored document checksum does not match the catalog")


async def run_once(catalog: IngestionCatalog | None = None) -> bool:
    catalog = catalog or get_catalog()
    job = await catalog.claim()
    if job is None:
        return False

    stop = asyncio.Event()
    heartbeat = asyncio.create_task(_heartbeat(catalog, job, stop))
    document_id, token = job["document_id"], job["token"]
    paths = []
    try:
        document = await catalog.document(document_id)
        try:
            source = await asyncio.to_thread(resolve_document, document_id, document["object_key"])
        except FileNotFoundError as exc:
            raise DocumentParsingError("Stored document is unavailable") from exc
        await asyncio.to_thread(_verify_checksum, source, document["sha256"])
        parsed = await asyncio.to_thread(parse_file, source, document_id, document["filename"])
        await _stage(catalog, job, "ocr")
        parsed = await asyncio.to_thread(enrich_scanned_pdf, source, parsed)
        parsed.metadata["extraction_quality"] = extraction_quality(parsed)
        quality = parsed.metadata["extraction_quality"]
        if not quality["text_characters"]:
            raise DocumentParsingError("No extractable text was found")

        await _stage(catalog, job, "preprocessing")
        processed = await asyncio.to_thread(preprocess, parsed)
        processed.metadata.update(source_sha256=document["sha256"], file_type=document["file_type"])
        await _stage(catalog, job, "chunking")
        chunks = await asyncio.to_thread(
            chunk_document, processed, checksum=document["sha256"],
            limit=settings.CHUNK_MAX_CHARS, overlap=settings.CHUNK_OVERLAP_CHARS,
            max_chunks=settings.INGESTION_MAX_CHUNKS,
        )
        if not chunks:
            raise DocumentParsingError("No usable chunks were produced")

        for kind, content in (
            ("parsed", parsed.model_dump_json()),
            ("processed", processed.model_dump_json()),
            ("chunks", CHUNKS.dump_json(chunks).decode()),
        ):
            path = artifact_path(kind, document_id, token)
            await asyncio.to_thread(write_text_atomic, path, content)
            paths.append(path)
        published = await catalog.advance(
            job, status="ready", stage="ready", artifact=token, chunk_count=len(chunks)
        )
        if not published:
            raise LeaseLost
    except LeaseLost:
        logger.info("Discarding superseded ingestion attempt for job %s", job["job_id"])
        for path in paths:
            await asyncio.to_thread(path.unlink, missing_ok=True)
    except (SQLAlchemyError, OSError):
        # A lost commit acknowledgement can leave a successfully published artifact.
        # Keep attempt files and let the lease expire rather than removing them.
        logger.exception("Infrastructure failure during ingestion job %s", job["job_id"])
    except Exception as exc:
        if isinstance(exc, DocumentParsingError):
            message = str(exc)
        else:
            logger.exception("Unhandled ingestion job error for job %s", job["job_id"])
            message = "Unexpected document processing error"
        await catalog.advance(job, status="failed", stage="failed", error=message[:300])
        for path in paths:
            await asyncio.to_thread(path.unlink, missing_ok=True)
    finally:
        stop.set()
        await heartbeat
    return True


async def run_worker(once: bool) -> None:
    if settings.STORAGE_PROVIDER.lower() != "local":
        raise ValueError("The ingestion worker requires local document storage")
    if once:
        await run_once()
        return
    while True:
        try:
            if not await run_once():
                await wait_for_work()
        except (SQLAlchemyError, OSError):
            logger.exception("Ingestion infrastructure is unavailable; retrying")
            await asyncio.sleep(2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local document ingestion worker")
    parser.add_argument("--once", action="store_true", help="Claim and process at most one job")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_worker(args.once))


if __name__ == "__main__":
    main()
