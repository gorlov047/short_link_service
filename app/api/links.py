from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import RedirectResponse
from redis.asyncio import Redis
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_optional_user
from app.core.config import get_settings
from app.db.session import get_db, get_redis
from app.models import ExpiredLink, Link, User
from app.schemas.link import CleanupConfigUpdate, ExpiredLinkRead, LinkCreate, LinkRead, LinkStats, LinkUpdate
from app.services.cache import invalidate_link_cache, invalidate_stats_cache, redirect_cache_key, stats_cache_key
from app.services.links import cleanup_expired_links, cleanup_stale_links, get_unique_short_code

router = APIRouter(tags=["links"])
settings = get_settings()


def _normalize_dt(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


async def _get_active_link_or_404(session: AsyncSession, redis: Redis, short_code: str) -> Link:
    await cleanup_expired_links(session, redis)
    link = await session.scalar(select(Link).where(Link.short_code == short_code))
    if not link:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")
    return link


def _to_link_read(link: Link) -> LinkRead:
    return LinkRead(
        short_code=link.short_code,
        short_url=f"{settings.base_url}{settings.api_prefix}/links/{link.short_code}",
        original_url=link.original_url,
        created_at=link.created_at,
        expires_at=link.expires_at,
        owner_id=link.owner_id,
    )


@router.post("/links/shorten", response_model=LinkRead, status_code=status.HTTP_201_CREATED)
async def create_short_link(
    payload: LinkCreate,
    session: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    user: User | None = Depends(get_optional_user),
) -> LinkRead:
    await cleanup_expired_links(session, redis)
    expires_at = _normalize_dt(payload.expires_at)
    if expires_at and expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="expires_at must be in the future")
    short_code = payload.custom_alias or await get_unique_short_code(session)
    existing = await session.scalar(select(Link).where(Link.short_code == short_code))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Alias already in use")
    link = Link(
        short_code=short_code,
        original_url=str(payload.original_url),
        expires_at=expires_at,
        owner_id=user.id if user else None,
    )
    session.add(link)
    await session.commit()
    await session.refresh(link)
    return _to_link_read(link)


@router.get("/links/{short_code}/details", response_model=LinkRead)
async def get_link_details(
    short_code: str,
    session: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> LinkRead:
    link = await _get_active_link_or_404(session, redis, short_code)
    return _to_link_read(link)


@router.get("/links/search", response_model=list[LinkRead])
async def search_links_by_original_url(
    original_url: str = Query(...),
    session: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> list[LinkRead]:
    await cleanup_expired_links(session, redis)
    result = await session.scalars(select(Link).where(Link.original_url == original_url).order_by(Link.created_at.desc()))
    return [_to_link_read(link) for link in result.all()]


@router.get("/links/{short_code}/stats", response_model=LinkStats)
async def get_link_stats(
    short_code: str,
    session: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> LinkStats:
    cached = await redis.get(stats_cache_key(short_code))
    if cached:
        return LinkStats.model_validate_json(cached)
    link = await _get_active_link_or_404(session, redis, short_code)
    stats = LinkStats(
        short_code=link.short_code,
        original_url=link.original_url,
        created_at=link.created_at,
        click_count=link.click_count,
        last_accessed_at=link.last_accessed_at,
        expires_at=link.expires_at,
    )
    await redis.set(stats_cache_key(short_code), stats.model_dump_json(), ex=settings.cache_ttl_seconds)
    return stats


@router.put("/links/{short_code}", response_model=LinkRead)
async def update_link(
    short_code: str,
    payload: LinkUpdate,
    session: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    user: User = Depends(get_current_user),
) -> LinkRead:
    link = await _get_active_link_or_404(session, redis, short_code)
    if link.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can update only your own links")
    link.original_url = str(payload.original_url)
    await session.commit()
    await session.refresh(link)
    await invalidate_link_cache(redis, short_code)
    return _to_link_read(link)


@router.delete("/links/{short_code}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_link(
    short_code: str,
    session: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    user: User = Depends(get_current_user),
) -> Response:
    link = await _get_active_link_or_404(session, redis, short_code)
    if link.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can delete only your own links")
    await session.delete(link)
    await session.commit()
    await invalidate_link_cache(redis, short_code)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/links/expired/history", response_model=list[ExpiredLinkRead])
async def get_expired_history(
    session: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> list[ExpiredLinkRead]:
    await cleanup_expired_links(session, redis)
    result = await session.scalars(select(ExpiredLink).order_by(desc(ExpiredLink.expired_at)).limit(100))
    return list(result.all())


@router.post("/links/cleanup/stale")
async def run_stale_cleanup(
    payload: CleanupConfigUpdate | None = None,
    session: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> dict[str, int]:
    removed = await cleanup_stale_links(session, redis, payload.days if payload else None)
    return {"removed": removed}


@router.get("/links/popular", response_model=list[LinkStats])
async def get_popular_links(
    limit: int = Query(default=10, ge=1, le=50),
    session: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> list[LinkStats]:
    await cleanup_expired_links(session, redis)
    result = await session.scalars(select(Link).order_by(desc(Link.click_count), desc(Link.created_at)).limit(limit))
    return [
        LinkStats(
            short_code=link.short_code,
            original_url=link.original_url,
            created_at=link.created_at,
            click_count=link.click_count,
            last_accessed_at=link.last_accessed_at,
            expires_at=link.expires_at,
        )
        for link in result.all()
    ]


@router.get("/links/{short_code}", include_in_schema=False)
async def redirect_to_original(
    short_code: str,
    session: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> RedirectResponse:
    await cleanup_expired_links(session, redis)
    cached_url = await redis.get(redirect_cache_key(short_code))
    if cached_url:
        link = await session.scalar(select(Link).where(Link.short_code == short_code))
        if link:
            link.click_count += 1
            link.last_accessed_at = datetime.now(timezone.utc)
            await session.commit()
            await invalidate_stats_cache(redis, short_code)
        return RedirectResponse(url=cached_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    link = await session.scalar(select(Link).where(Link.short_code == short_code))
    if not link:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")
    link.click_count += 1
    link.last_accessed_at = datetime.now(timezone.utc)
    await session.commit()
    await redis.set(redirect_cache_key(short_code), link.original_url, ex=settings.cache_ttl_seconds)
    await invalidate_stats_cache(redis, short_code)
    return RedirectResponse(url=link.original_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
