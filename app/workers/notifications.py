import asyncio
import logging

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings

logger = logging.getLogger(__name__)


def _client() -> Redis:
    return Redis.from_url(settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=4)


async def wake_worker() -> None:
    if not settings.INGESTION_REDIS_WAKE:
        return
    try:
        async with _client() as redis:
            async with redis.pipeline() as pipe:
                await pipe.lpush(settings.INGESTION_REDIS_KEY, "work").ltrim(
                    settings.INGESTION_REDIS_KEY, 0, 127
                ).execute()
    except (RedisError, OSError):
        logger.warning("Worker notification unavailable; the catalog will be polled")


async def wait_for_work() -> None:
    if settings.INGESTION_REDIS_WAKE:
        try:
            async with _client() as redis:
                await redis.blpop(settings.INGESTION_REDIS_KEY, timeout=2)
                return
        except (RedisError, OSError):
            logger.warning("Worker notification unavailable; polling the catalog")
    await asyncio.sleep(2)
