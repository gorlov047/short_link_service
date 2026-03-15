from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.core.security import create_access_token, decode_access_token, get_password_hash, verify_password
from app.models import Link
from app.schemas.link import LinkCreate
from app.services.cache import invalidate_link_cache, invalidate_stats_cache, redirect_cache_key, stats_cache_key
from app.services.links import cleanup_expired_links, generate_short_code, get_unique_short_code


def test_generate_short_code_has_expected_length_and_charset():
    short_code = generate_short_code(10)

    assert len(short_code) == 10
    assert short_code.isalnum()


@pytest.mark.asyncio
async def test_get_unique_short_code_retries_on_collision(db_session, mocker):
    db_session.add(Link(short_code="taken123", original_url="https://example.com/taken"))
    await db_session.commit()

    mocked_generator = mocker.patch(
        "app.services.links.generate_short_code",
        side_effect=["taken123", "fresh123"],
    )

    unique_code = await get_unique_short_code(db_session)

    assert unique_code == "fresh123"
    assert mocked_generator.call_count == 2


def test_password_hashing_and_jwt_roundtrip():
    hashed = get_password_hash("strongpass123")
    token = create_access_token("42")

    assert hashed != "strongpass123"
    assert verify_password("strongpass123", hashed) is True
    assert verify_password("wrongpass", hashed) is False
    assert decode_access_token(token) == "42"
    assert decode_access_token(token + "broken") is None


def test_link_create_requires_minute_precision_for_expiration():
    with pytest.raises(ValidationError):
        LinkCreate(
            original_url="https://example.com/test",
            custom_alias="alias123",
            expires_at=datetime.now(timezone.utc).replace(second=30, microsecond=0),
        )


@pytest.mark.asyncio
async def test_cache_helpers_remove_keys(redis_client):
    await redis_client.set(redirect_cache_key("abc"), "https://example.com")
    await redis_client.set(stats_cache_key("abc"), '{"click_count": 1}')

    await invalidate_stats_cache(redis_client, "abc")
    assert await redis_client.get(stats_cache_key("abc")) is None
    assert await redis_client.get(redirect_cache_key("abc")) == "https://example.com"

    await invalidate_link_cache(redis_client, "abc")
    assert await redis_client.get(redirect_cache_key("abc")) is None


@pytest.mark.asyncio
async def test_cleanup_expired_links_removes_and_archives_records(db_session, redis_client):
    db_session.add(
        Link(
            short_code="cleanup1",
            original_url="https://example.com/cleanup",
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        )
    )
    await db_session.commit()

    removed = await cleanup_expired_links(db_session, redis_client)

    assert removed == 1
    assert await db_session.get(Link, 1) is None
