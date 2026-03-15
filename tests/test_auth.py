import pytest


@pytest.mark.asyncio
async def test_register_and_login_success(client):
    register_response = await client.post(
        "/api/auth/register",
        json={"email": "user@example.com", "password": "strongpass123"},
    )

    assert register_response.status_code == 201
    assert register_response.json()["email"] == "user@example.com"

    login_response = await client.post(
        "/api/auth/login",
        data={"username": "user@example.com", "password": "strongpass123"},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )

    assert login_response.status_code == 200
    assert "access_token" in login_response.json()


@pytest.mark.asyncio
async def test_register_duplicate_email_returns_conflict(client):
    payload = {"email": "duplicate@example.com", "password": "strongpass123"}

    first_response = await client.post("/api/auth/register", json=payload)
    second_response = await client.post("/api/auth/register", json=payload)

    assert first_response.status_code == 201
    assert second_response.status_code == 409
    assert second_response.json()["detail"] == "Email already registered"


@pytest.mark.asyncio
async def test_login_with_wrong_password_returns_unauthorized(client):
    await client.post(
        "/api/auth/register",
        json={"email": "user@example.com", "password": "strongpass123"},
    )

    response = await client.post(
        "/api/auth/login",
        data={"username": "user@example.com", "password": "wrongpass"},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect credentials"
