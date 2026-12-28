
from contextlib import asynccontextmanager

from fastapi import FastAPI
from app.api.routes.documents import router as documents_router
from app.core.config import settings
from app.api.routes.health import router as health_router
from app.api.routes.ingestion import router as ingestion_router
from app.api.routes.parsing import router as parsing_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Starting Enterprise Advanced RAG Platform")

    yield

    print("Shutting down Enterprise Advanced RAG Platform")


app = FastAPI(
    title=settings.APP_NAME,
    description="Production-grade Enterprise RAG Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(health_router, prefix="/api/v1")
app.include_router(documents_router,prefix="/api/v1")
app.include_router(parsing_router, prefix="/api/v1")
app.include_router(ingestion_router, prefix="/api/v1")

@app.get("/")
async def root():
    return {
        "application": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "status": "running"
    }
