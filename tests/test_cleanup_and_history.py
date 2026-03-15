from datetime import datetime, timedelta, timezone

import pytest

from app.models import Link


@pytest.mark.asyncio
async def test_expired_link_is_archived_on_access(client, db_session):
    expired_link = Link(
        short_code="expired1",
        original_url="https://example.com/expired",
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    db_session.add(expired_link)
    await db_session.commit()

    stats_response = await client.get("/api/links/expired1/stats")
    history_response = await client.get("/api/links/expired/history")

    assert stats_response.status_code == 404
    assert history_response.status_code == 200
    assert any(item["short_code"] == "expired1" and item["removal_reason"] == "expired" for item in history_response.json())


@pytest.mark.asyncio
async def test_stale_cleanup_moves_old_links_to_history(client, db_session):
    stale_link = Link(
        short_code="stale1",
        original_url="https://example.com/stale",
        created_at=datetime.now(timezone.utc) - timedelta(days=120),
        last_accessed_at=datetime.now(timezone.utc) - timedelta(days=90),
    )
    db_session.add(stale_link)
    await db_session.commit()

    cleanup_response = await client.post("/api/links/cleanup/stale", json={"days": 30})
    history_response = await client.get("/api/links/expired/history")

    assert cleanup_response.status_code == 200
    assert cleanup_response.json()["removed"] == 1
    assert any(item["short_code"] == "stale1" and item["removal_reason"] == "stale" for item in history_response.json())
