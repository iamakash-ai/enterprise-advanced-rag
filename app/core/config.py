
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):

    APP_NAME: str = "Enterprise Advanced RAG"
    APP_ENV: str = "local"
    APP_DEBUG: bool = False

    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000

    DATABASE_URL: str
    QDRANT_URL: str
    QDRANT_API_KEY: str | None = None
    REDIS_URL: str

    LLM_PROVIDER: str = "ollama"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    LLM_MODEL: str = "qwen2.5:7b"
    EMBEDDING_MODEL: str = "BAAI/bge-m3"

    AWS_REGION: str = "ap-south-1"
    AWS_S3_BUCKET: str | None = None
    STORAGE_PROVIDER: str = "local"
    LOCAL_STORAGE_PATH: str = "storage/documents"
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )
    # Document parsing configuration

    PARSER_PROVIDER: Literal["docling", "native"] = "docling"

    PARSER_FALLBACK_ENABLED: bool = True

    PDF_PARSER: Literal[
        "default", "docling", "pypdf"
    ] = "default"

    DOCX_PARSER: Literal[
        "default", "docling", "python-docx"
    ] = "default"

    PPTX_PARSER: Literal[
        "default", "docling", "python-pptx"
    ] = "default"

    XLSX_PARSER: Literal[
        "default", "docling", "openpyxl"
    ] = "default"

    HTML_PARSER: Literal[
        "default", "docling", "beautifulsoup"
    ] = "default"

    MD_PARSER: Literal[
        "default", "docling", "text"
    ] = "default"

    TXT_PARSER: Literal["text"] = "text"

    INGESTION_DATABASE_URL: str | None = None
    INGESTION_DB_SCHEMA: str = "rag_ingestion"
    INGESTION_AUTO_QUEUE: bool = True
    INGESTION_REDIS_WAKE: bool = True
    INGESTION_REDIS_KEY: str = "rag:ingestion:wake"
    INGESTION_ARTIFACT_ROOT: str = "storage"
    INGESTION_MAX_CHUNKS: int = Field(default=5000, ge=1, le=20000)
    CHUNK_MAX_CHARS: int = Field(default=1800, ge=128, le=8000)
    CHUNK_OVERLAP_CHARS: int = Field(default=150, ge=0)
    OCR_PROVIDER: Literal["rapidocr", "disabled"] = "rapidocr"
    OCR_MODEL_DIR: str = "~/.cache/docling/models/RapidOcr"
    OCR_LANGUAGE: str = "en"
    OCR_MAX_PAGES: int = Field(default=100, ge=1, le=300)

    @model_validator(mode="after")
    def validate_chunk_budget(self) -> "Settings":
        if self.CHUNK_OVERLAP_CHARS >= self.CHUNK_MAX_CHARS // 2:
            raise ValueError("CHUNK_OVERLAP_CHARS must be less than half of CHUNK_MAX_CHARS")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
