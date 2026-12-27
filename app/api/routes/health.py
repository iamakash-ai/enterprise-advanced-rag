
import asyncio
import httpx
import asyncpg

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from redis.asyncio import Redis

from app.core.config import settings

router = APIRouter(tags=["Health"])


@router.get("/health/live")
async def liveness():
    return {"status": "alive"}


async def check_postgres():
    connection = await asyncpg.connect(
        settings.DATABASE_URL.replace(
            "postgresql+asyncpg://",
            "postgresql://",
            1
        ),
        timeout=3
    )

    try:
        await connection.fetchval("SELECT 1")
    finally:
        await connection.close()


async def check_redis():
    client = Redis.from_url(
        settings.REDIS_URL,
        socket_connect_timeout=3
    )

    try:
        await client.ping()
    finally:
        await client.aclose()


async def check_qdrant():
    headers = {}

    if settings.QDRANT_API_KEY:
        headers["api-key"] = settings.QDRANT_API_KEY

    async with httpx.AsyncClient(timeout=3) as client:
        response = await client.get(
            f"{settings.QDRANT_URL.rstrip('/')}/collections",
            headers=headers
        )
        response.raise_for_status()


@router.get("/health/ready")
async def readiness():
    checks = {
        "postgres": check_postgres(),
        "redis": check_redis(),
        "qdrant": check_qdrant()
    }

    results = await asyncio.gather(
        *checks.values(),
        return_exceptions=True
    )

    services = {}

    for name, result in zip(checks.keys(), results):
        services[name] = (
            "healthy"
            if not isinstance(result, BaseException)
            else "unavailable"
        )

    ready = all(
        status == "healthy"
        for status in services.values()
    )

    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "not_ready",
            "services": services
        }
    )
