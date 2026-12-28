import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch, parser_settings):
    from app.core.config import settings
    from app.ingestion.pipelines import parsing_pipeline
    from app.main import app
    from app.services import document_service

    documents = tmp_path / "documents"
    monkeypatch.setattr(document_service, "STORAGE_DIR", documents)
    monkeypatch.setattr(parsing_pipeline, "PARSED_DIR", tmp_path / "parsed")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_PATH", str(documents))
    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "local")
    monkeypatch.setattr(settings, "INGESTION_DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'catalog.db'}")
    monkeypatch.setattr(settings, "INGESTION_ARTIFACT_ROOT", str(tmp_path / "artifacts"))
    monkeypatch.setattr(settings, "INGESTION_REDIS_WAKE", False)
    monkeypatch.setattr(settings, "INGESTION_AUTO_QUEUE", True)

    with TestClient(app) as client:
        yield client
