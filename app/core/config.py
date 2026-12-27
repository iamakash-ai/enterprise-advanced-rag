
from functools import lru_cache
from pathlib import Path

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


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
