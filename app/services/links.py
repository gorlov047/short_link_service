import secrets
import string
from datetime import datetime, timedelta, timezone

from redis.asyncio import Redis
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import ExpiredLink, Link
from app.services.cache import invalidate_link_cache

settings = get_settings()
ALPHABET = string.ascii_letters + string.digits


def generate_short_code(length: int = 7) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def normalize_utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


async def archive_and_delete_link(
    session: AsyncSession,
    redis: Redis,
    link: Link,
    removal_reason: str,
) -> None:
    session.add(
        ExpiredLink(
            short_code=link.short_code,
            original_url=link.original_url,
            created_at=link.created_at,
            click_count=link.click_count,
            last_accessed_at=link.last_accessed_at,
            removal_reason=removal_reason,
        )
    )
    await session.delete(link)
    await invalidate_link_cache(redis, link.short_code)


async def cleanup_expired_links(session: AsyncSession, redis: Redis) -> int:
    now = datetime.now(timezone.utc)
    result = await session.scalars(select(Link).where(Link.expires_at.is_not(None), Link.expires_at <= now))
    links = result.all()
    for link in links:
        await archive_and_delete_link(session, redis, link, "expired")
    if links:
        await session.commit()
    return len(links)


async def cleanup_stale_links(session: AsyncSession, redis: Redis, days: int | None = None) -> int:
    threshold = datetime.now(timezone.utc) - timedelta(days=days or settings.default_unused_days)
    result = await session.scalars(
        select(Link).where(
            or_(
                Link.last_accessed_at.is_not(None),
                Link.created_at <= threshold,
            )
        )
    )
    links = []
    for link in result:
        activity_time = normalize_utc_datetime(link.last_accessed_at or link.created_at)
        if activity_time <= threshold:
            links.append(link)
    for link in links:
        await archive_and_delete_link(session, redis, link, "stale")
    if links:
        await session.commit()
    return len(links)


async def get_unique_short_code(session: AsyncSession) -> str:
    while True:
        code = generate_short_code()
        existing = await session.scalar(select(Link.id).where(Link.short_code == code))
        if not existing:
            return code
