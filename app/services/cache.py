from redis.asyncio import Redis

from app.core.config import get_settings

settings = get_settings()


def redirect_cache_key(short_code: str) -> str:
    return f"redirect:{short_code}"


def stats_cache_key(short_code: str) -> str:
    return f"stats:{short_code}"


async def invalidate_link_cache(redis: Redis, short_code: str) -> None:
    await redis.delete(redirect_cache_key(short_code), stats_cache_key(short_code))


async def invalidate_stats_cache(redis: Redis, short_code: str) -> None:
    await redis.delete(stats_cache_key(short_code))
