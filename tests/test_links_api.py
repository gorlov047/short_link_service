from datetime import datetime, timedelta, timezone

import pytest


@pytest.mark.asyncio
async def test_create_public_link_and_read_details(client):
    response = await client.post(
        "/api/links/shorten",
        json={"original_url": "https://example.com/public", "custom_alias": "public1"},
    )

    assert response.status_code == 201
    assert response.json()["short_code"] == "public1"

    details_response = await client.get("/api/links/public1/details")

    assert details_response.status_code == 200
    assert details_response.json()["original_url"] == "https://example.com/public"


@pytest.mark.asyncio
async def test_create_private_link_search_redirect_and_stats(client, user_headers, redis_client):
    create_response = await client.post(
        "/api/links/shorten",
        json={
            "original_url": "https://example.com/private",
            "custom_alias": "owner1",
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=2)).replace(second=0, microsecond=0).isoformat(),
        },
        headers=user_headers,
    )
    assert create_response.status_code == 201

    search_response = await client.get(
        "/api/links/search",
        params={"original_url": "https://example.com/private"},
    )
    assert search_response.status_code == 200
    assert search_response.json()[0]["short_code"] == "owner1"

    redirect_response = await client.get("/api/links/owner1", follow_redirects=False)
    assert redirect_response.status_code == 307
    assert redirect_response.headers["location"] == "https://example.com/private"

    stats_response = await client.get("/api/links/owner1/stats")
    assert stats_response.status_code == 200
    assert stats_response.json()["click_count"] == 1
    assert await redis_client.get("stats:owner1") is not None
    assert await redis_client.get("redirect:owner1") == "https://example.com/private"


@pytest.mark.asyncio
async def test_create_link_rejects_alias_conflict(client):
    payload = {"original_url": "https://example.com/one", "custom_alias": "dup-alias"}

    first = await client.post("/api/links/shorten", json=payload)
    second = await client.post("/api/links/shorten", json=payload)

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["detail"] == "Alias already in use"


@pytest.mark.asyncio
async def test_create_link_rejects_past_expiration(client):
    response = await client.post(
        "/api/links/shorten",
        json={
            "original_url": "https://example.com/expired",
            "custom_alias": "expired-now",
            "expires_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).replace(second=0, microsecond=0).isoformat(),
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "expires_at must be in the future"


@pytest.mark.asyncio
async def test_create_link_rejects_invalid_expiration_precision(client):
    response = await client.post(
        "/api/links/shorten",
        json={
            "original_url": "https://example.com/expired",
            "custom_alias": "bad-precision",
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=2)).replace(second=30, microsecond=0).isoformat(),
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_update_and_delete_link_for_owner(client, user_headers, redis_client):
    await client.post(
        "/api/links/shorten",
        json={"original_url": "https://example.com/original", "custom_alias": "owned-link"},
        headers=user_headers,
    )
    await redis_client.set("redirect:owned-link", "https://example.com/original")
    await redis_client.set("stats:owned-link", '{"click_count": 5}')

    update_response = await client.put(
        "/api/links/owned-link",
        json={"original_url": "https://example.com/updated"},
        headers=user_headers,
    )
    assert update_response.status_code == 200
    assert update_response.json()["original_url"] == "https://example.com/updated"
    assert await redis_client.get("redirect:owned-link") is None
    assert await redis_client.get("stats:owned-link") is None

    delete_response = await client.delete("/api/links/owned-link", headers=user_headers)
    assert delete_response.status_code == 204

    stats_response = await client.get("/api/links/owned-link/stats")
    assert stats_response.status_code == 404


@pytest.mark.asyncio
async def test_update_and_delete_forbidden_for_non_owner(client, user_headers, second_user_headers):
    await client.post(
        "/api/links/shorten",
        json={"original_url": "https://example.com/private", "custom_alias": "private-link"},
        headers=user_headers,
    )

    update_response = await client.put(
        "/api/links/private-link",
        json={"original_url": "https://example.com/hijack"},
        headers=second_user_headers,
    )
    delete_response = await client.delete("/api/links/private-link", headers=second_user_headers)

    assert update_response.status_code == 403
    assert delete_response.status_code == 403


@pytest.mark.asyncio
async def test_delete_requires_authentication(client):
    response = await client.delete("/api/links/no-auth")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_popular_links_returns_sorted_results(client):
    await client.post("/api/links/shorten", json={"original_url": "https://example.com/a", "custom_alias": "pop-a"})
    await client.post("/api/links/shorten", json={"original_url": "https://example.com/b", "custom_alias": "pop-b"})

    await client.get("/api/links/pop-a", follow_redirects=False)
    await client.get("/api/links/pop-a", follow_redirects=False)
    await client.get("/api/links/pop-b", follow_redirects=False)

    response = await client.get("/api/links/popular")

    assert response.status_code == 200
    payload = response.json()
    assert payload[0]["short_code"] == "pop-a"
    assert payload[0]["click_count"] >= payload[1]["click_count"]
