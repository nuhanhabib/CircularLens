from httpx import AsyncClient
from redis.asyncio import Redis

from app.api.deps import get_rate_limiter
from app.services.rate_limit import RateLimiter
from tests.conftest import PASSWORD, register

# conftest sets LOGIN_MAX_ATTEMPTS=5.
LIMIT = 5


async def test_login_is_rate_limited_per_email(client: AsyncClient, make_client) -> None:  # type: ignore[no-untyped-def]
    await register(client, "target@example.com")
    attacker = await make_client()
    bad = {"email": "target@example.com", "password": "wrong password"}

    statuses = [
        (await attacker.post("/api/auth/login", json=bad)).status_code for _ in range(LIMIT)
    ]
    blocked = await attacker.post("/api/auth/login", json=bad)

    assert statuses == [401] * LIMIT
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0

    # Even the right password is refused while the window is closed.
    good = {"email": "target@example.com", "password": PASSWORD}
    assert (await attacker.post("/api/auth/login", json=good)).status_code == 429


async def test_login_is_rate_limited_per_address(make_client) -> None:  # type: ignore[no-untyped-def]
    attacker = await make_client()

    for i in range(LIMIT):
        body = {"email": f"user{i}@example.com", "password": "wrong password"}
        assert (await attacker.post("/api/auth/login", json=body)).status_code == 401

    body = {"email": "fresh@example.com", "password": "wrong password"}
    assert (await attacker.post("/api/auth/login", json=body)).status_code == 429


async def test_limiter_fails_closed_when_redis_is_down(app, client: AsyncClient) -> None:  # type: ignore[no-untyped-def]
    unreachable = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2)
    app.dependency_overrides[get_rate_limiter] = lambda: RateLimiter(unreachable)
    try:
        response = await client.post(
            "/api/auth/login", json={"email": "x@example.com", "password": "whatever"}
        )
    finally:
        app.dependency_overrides.clear()
        await unreachable.aclose()

    assert response.status_code == 503
