import asyncio
import os
from io import BytesIO

import pytest

from app.core.config import settings
from app.workers.ingestion import run_once


def upload(client, name, value, mime):
    response = client.post("/api/v1/documents/upload", files={"file": (name, value, mime)})
    assert response.status_code == 201, response.json()
    return response.json()


def test_upload_dedup_background_processing_and_chunks(client, monkeypatch):
    monkeypatch.setattr(settings, "CHUNK_MAX_CHARS", 240)
    monkeypatch.setattr(settings, "CHUNK_OVERLAP_CHARS", 30)
    content = b"Production engineering practices. " * 40
    first = upload(client, "operations.txt", content, "text/plain")
    duplicate = upload(client, "another-name.txt", content, "text/plain")
    assert first["document_id"] == duplicate["document_id"] and duplicate["duplicate"]
    document_id = first["document_id"]

    queued = client.post(f"/api/v1/documents/{document_id}/process")
    assert queued.status_code == 202
    job_id = queued.json()["job_id"]
    assert queued.json()["status"] == "queued"
    assert client.get(f"/api/v1/documents/{document_id}/chunks").status_code == 409
    assert asyncio.run(run_once())
    assert not asyncio.run(run_once())

    job = client.get(f"/api/v1/jobs/{job_id}").json()
    assert job["status"] == "ready" and job["attempts"] == 1
    assert client.post(f"/api/v1/documents/{document_id}/process").json()["job_id"] == job_id
    chunks = client.get(f"/api/v1/documents/{document_id}/chunks?offset=1&limit=2").json()
    assert chunks["total"] == job["chunk_count"] > 2
    assert [chunk["position"] for chunk in chunks["chunks"]] == [1, 2]
    assert all(
        chunk["source_sha256"] == first["sha256"] and len(chunk["text"]) <= 240
        for chunk in chunks["chunks"]
    )


def test_failed_extraction_can_be_requeued(client):
    document_id = upload(client, "empty.txt", b" \n\t ", "text/plain")["document_id"]
    job = client.post(f"/api/v1/documents/{document_id}/process").json()
    assert asyncio.run(run_once())
    failed = client.get(f"/api/v1/jobs/{job['job_id']}").json()
    assert failed["status"] == "failed" and "No extractable text" in failed["error"]
    assert client.get(f"/api/v1/documents/{document_id}/chunks").status_code == 409
    retried = client.post(f"/api/v1/documents/{document_id}/process").json()
    assert retried["status"] == "queued" and retried["job_id"] == job["job_id"]


@pytest.mark.skipif(os.getenv("RUN_DOCLING_OCR_SMOKE") != "1", reason="requires local OCR model files")
def test_real_scanned_pdf_reaches_chunks(client, parser_settings):
    from PIL import Image, ImageDraw, ImageFont

    parser_settings.PDF_PARSER = "pypdf"
    image = Image.new("RGB", (1300, 600), "white")
    draw = ImageDraw.Draw(image)
    draw.text((90, 150), "Warehouse Inventory", font=ImageFont.load_default(size=78), fill="black")
    draw.text((90, 270), "Stock count is twenty units.", font=ImageFont.load_default(size=56), fill="black")
    data = BytesIO()
    image.save(data, format="PDF")
    document_id = upload(client, "scanned.pdf", data.getvalue(), "application/pdf")["document_id"]
    queued = client.post(f"/api/v1/documents/{document_id}/process").json()
    assert asyncio.run(run_once())
    job = client.get(f"/api/v1/jobs/{queued['job_id']}").json()
    assert job["status"] == "ready", job
    chunks = client.get(f"/api/v1/documents/{document_id}/chunks").json()["chunks"]
    assert any("warehouse inventory" in block["text"].lower() for block in chunks)
    assert all(chunk["page_numbers"] == [1] for chunk in chunks)



def test_existing_local_upload_can_be_processed(client):
    from pathlib import Path
    from uuid import uuid4

    identifier = uuid4()
    existing = Path(settings.LOCAL_STORAGE_PATH)
    existing.mkdir(parents=True, exist_ok=True)
    (existing / f"{identifier}.txt").write_text("Existing document text")
    started = client.post(f"/api/v1/documents/{identifier}/process")
    assert started.status_code == 202
    assert asyncio.run(run_once())
    response = client.get(f"/api/v1/documents/{identifier}/chunks")
    assert response.status_code == 200
    assert response.json()["chunks"][0]["text"] == "Existing document text"


def test_upload_body_limit_with_and_without_content_length(client, monkeypatch):
    from app.api import upload_limit

    monkeypatch.setattr(upload_limit, "MAX_UPLOAD_BODY", 200)
    oversized = client.post("/api/v1/documents/upload", files={"file": ("big.txt", b"x" * 300)})
    assert oversized.status_code == 413
    boundary = "test-boundary"
    parts = (
        b'--test-boundary\r\nContent-Disposition: form-data; name="file"; filename="big.txt"\r\n',
        b"Content-Type: text/plain\r\n\r\n",
        b"x" * 300,
        b"\r\n--test-boundary--\r\n",
    )
    oversized = client.post(
        "/api/v1/documents/upload", content=iter(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    assert oversized.status_code == 413
