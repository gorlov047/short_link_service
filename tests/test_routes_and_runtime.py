from contextlib import asynccontextmanager
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select

from app.api.auth import login_user, register_user
from app.api.deps import get_current_user, get_optional_user, oauth2_scheme
from app.api.links import (
    _get_active_link_or_404,
    _normalize_dt,
    create_short_link,
    delete_link,
    get_expired_history,
    get_link_details,
    get_link_stats,
    get_popular_links,
    redirect_to_original,
    run_stale_cleanup,
    search_links_by_original_url,
    update_link,
)
from app.core.security import create_access_token
from app.db.session import get_db, get_redis, redis_client
from app.main import healthcheck, lifespan
from app.models import ExpiredLink, Link, User
from app.schemas.auth import UserCreate
from app.schemas.link import CleanupConfigUpdate, LinkCreate, LinkUpdate


@pytest.mark.asyncio
async def test_register_and_login_functions_directly(db_session):
    user = await register_user(UserCreate(email="direct@example.com", password="strongpass123"), db_session)
    assert user.email == "direct@example.com"

    token_response = await login_user(
        OAuth2PasswordRequestForm(
            username="direct@example.com",
            password="strongpass123",
            scope="",
            client_id=None,
            client_secret=None,
        ),
        db_session,
    )
    assert token_response.access_token

    with pytest.raises(HTTPException) as exc:
        await login_user(
            OAuth2PasswordRequestForm(
                username="direct@example.com",
                password="badpass",
                scope="",
                client_id=None,
                client_secret=None,
            ),
            db_session,
        )
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_dependency_helpers_return_expected_users(db_session):
    user = User(email="dep@example.com", password_hash="hashed")
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    token = create_access_token(str(user.id))
    current_user = await get_current_user(token, db_session)
    optional_user = await get_optional_user(db_session, token)
    no_user = await get_optional_user(db_session, None)

    assert current_user.id == user.id
    assert optional_user.id == user.id
    assert no_user is None

    with pytest.raises(HTTPException) as exc:
        await get_current_user("broken-token", db_session)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_db_and_redis_dependency_generators():
    async for session in get_db():
        assert session is not None
        break

    async for client in get_redis():
        assert client is redis_client
        break


@pytest.mark.asyncio
async def test_link_route_functions_directly(db_session, redis_client):
    owner = User(email="route-owner@example.com", password_hash="hashed")
    db_session.add(owner)
    await db_session.commit()
    await db_session.refresh(owner)

    created = await create_short_link(
        LinkCreate(original_url="https://example.com/direct", custom_alias="direct1"),
        db_session,
        redis_client,
        owner,
    )
    assert created.short_code == "direct1"

    details = await get_link_details("direct1", db_session, redis_client)
    assert details.original_url == "https://example.com/direct"

    search_results = await search_links_by_original_url("https://example.com/direct", db_session, redis_client)
    assert len(search_results) == 1

    stats = await get_link_stats("direct1", db_session, redis_client)
    assert stats.short_code == "direct1"

    redirect_response = await redirect_to_original("direct1", db_session, redis_client)
    assert redirect_response.headers["location"] == "https://example.com/direct"

    cached_stats = await get_link_stats("direct1", db_session, redis_client)
    assert cached_stats.click_count == 1

    updated = await update_link(
        "direct1",
        LinkUpdate(original_url="https://example.com/updated-direct"),
        db_session,
        redis_client,
        owner,
    )
    assert updated.original_url == "https://example.com/updated-direct"

    popular = await get_popular_links(10, db_session, redis_client)
    assert popular[0].short_code == "direct1"

    deletion = await delete_link("direct1", db_session, redis_client, owner)
    assert deletion.status_code == 204

    with pytest.raises(HTTPException) as exc:
        await get_link_details("direct1", db_session, redis_client)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_route_helpers_and_history_paths(db_session, redis_client):
    now = datetime.now(timezone.utc)
    db_session.add(
        Link(
            short_code="helper1",
            original_url="https://example.com/helper",
            expires_at=now,
        )
    )
    await db_session.commit()

    with pytest.raises(HTTPException) as exc:
        await _get_active_link_or_404(db_session, redis_client, "missing")
    assert exc.value.status_code == 404

    assert _normalize_dt(None) is None
    assert _normalize_dt(now.replace(tzinfo=None)).tzinfo is not None
    assert _normalize_dt(now).tzinfo is not None

    history_items = await get_expired_history(db_session, redis_client)
    assert any(item.short_code == "helper1" for item in history_items)


@pytest.mark.asyncio
async def test_run_stale_cleanup_function_directly(db_session, redis_client):
    db_session.add(
        Link(
            short_code="stale-direct",
            original_url="https://example.com/stale-direct",
            created_at=datetime(2020, 1, 1),
        )
    )
    await db_session.commit()

    result = await run_stale_cleanup(CleanupConfigUpdate(days=30), db_session, redis_client)
    assert result["removed"] == 1


@pytest.mark.asyncio
async def test_forbidden_direct_route_operations(db_session, redis_client):
    owner = User(email="owner2@example.com", password_hash="hashed")
    intruder = User(email="intruder@example.com", password_hash="hashed")
    db_session.add_all([owner, intruder])
    await db_session.commit()
    await db_session.refresh(owner)
    await db_session.refresh(intruder)

    db_session.add(Link(short_code="forbid1", original_url="https://example.com/f", owner_id=owner.id))
    await db_session.commit()

    with pytest.raises(HTTPException) as update_exc:
        await update_link(
            "forbid1",
            LinkUpdate(original_url="https://example.com/hack"),
            db_session,
            redis_client,
            intruder,
        )
    assert update_exc.value.status_code == 403

    with pytest.raises(HTTPException) as delete_exc:
        await delete_link("forbid1", db_session, redis_client, intruder)
    assert delete_exc.value.status_code == 403


@pytest.mark.asyncio
async def test_lifespan_and_healthcheck(mocker):
    cleanup_expired = mocker.patch("app.main.cleanup_expired_links", new_callable=AsyncMock)
    cleanup_stale = mocker.patch("app.main.cleanup_stale_links", new_callable=AsyncMock)
    scheduler = mocker.patch("app.main.scheduler")

    recorded = {}

    class FakeConn:
        async def run_sync(self, fn):
            recorded["run_sync"] = fn

    @asynccontextmanager
    async def fake_begin():
        yield FakeConn()

    class FakeEngine:
        def begin(self):
            return fake_begin()

        async def dispose(self):
            recorded["disposed"] = True

    class FakeRedisClient:
        async def aclose(self):
            recorded["redis_closed"] = True

    class FakeSessionContext:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, exc_type, exc, tb):
            return None

    mocker.patch("app.main.engine", new=FakeEngine())
    mocker.patch("app.main.redis_client", new=FakeRedisClient())
    mocker.patch("app.main.AsyncSessionLocal", return_value=FakeSessionContext())

    def store_job(func, *_args, **_kwargs):
        recorded["job"] = func

    scheduler.add_job.side_effect = store_job

    async with lifespan(None):
        scheduler.start.assert_called_once()
        assert "run_sync" in recorded
        await recorded["job"]()

    scheduler.shutdown.assert_called_once_with(wait=False)
    assert recorded["redis_closed"] is True
    assert recorded["disposed"] is True
    cleanup_expired.assert_awaited()
    cleanup_stale.assert_awaited()

    assert await healthcheck() == {"status": "ok"}
