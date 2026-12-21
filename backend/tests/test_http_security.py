import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from starlette.requests import Request

from app.core.client_ip import client_ip
from app.core.config import Settings
from app.main import create_app
from tests.conftest import FRONTEND_ORIGIN, PASSWORD


async def test_security_headers_on_every_response(client: AsyncClient) -> None:
    for path in ("/api/health", "/api/auth/me", "/api/does-not-exist"):
        headers = (await client.get(path)).headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert headers["referrer-policy"] == "no-referrer"
        assert "default-src 'none'" in headers["content-security-policy"]
        assert headers["cache-control"] == "no-store"
        assert "x-request-id" in headers


async def test_hsts_only_in_production(client: AsyncClient) -> None:
    assert "strict-transport-security" not in (await client.get("/api/health")).headers


async def test_state_changing_request_without_origin_is_refused(app) -> None:  # type: ignore[no-untyped-def]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        response = await c.post(
            "/api/auth/register", json={"email": "csrf@example.com", "password": PASSWORD}
        )
    assert response.status_code == 403


async def test_state_changing_request_from_foreign_origin_is_refused(app) -> None:  # type: ignore[no-untyped-def]
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
        headers={"Origin": "https://evil.example"},
    ) as c:
        response = await c.post("/api/auth/logout")
    assert response.status_code == 403


async def test_cors_allows_only_the_frontend_origin(client: AsyncClient) -> None:
    def preflight(origin: str) -> dict[str, str]:
        return {"Origin": origin, "Access-Control-Request-Method": "POST"}

    allowed = await client.options("/api/auth/login", headers=preflight(FRONTEND_ORIGIN))
    denied = await client.options("/api/auth/login", headers=preflight("https://evil.example"))

    assert allowed.headers["access-control-allow-origin"] == FRONTEND_ORIGIN
    assert allowed.headers["access-control-allow-credentials"] == "true"
    assert "access-control-allow-origin" not in denied.headers


async def test_unexpected_errors_return_no_stack_trace(app, client: AsyncClient) -> None:  # type: ignore[no-untyped-def]
    @app.get("/api/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    response = await client.get("/api/boom")

    assert response.status_code == 500
    assert "secret internal detail" not in response.text
    assert "Traceback" not in response.text
    assert response.json()["request_id"] == response.headers["x-request-id"]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_api_docs_are_disabled_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://circularlens.example")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("PROXY_SHARED_SECRET", SECRET)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    production = create_app(Settings())  # type: ignore[call-arg]

    paths = {getattr(route, "path", "") for route in production.routes}
    assert "/api/docs" not in paths
    assert "/api/openapi.json" not in paths


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"COOKIE_SECURE": "false"}, "COOKIE_SECURE"),
        ({"FRONTEND_ORIGIN": "http://circularlens.example"}, "https"),
        ({"PROXY_SHARED_SECRET": "too-short"}, "PROXY_SHARED_SECRET"),
        ({"EMBEDDING_PROVIDER": "fake"}, "GEMINI_API_KEY"),
    ],
)
def test_unsafe_production_settings_are_refused(
    monkeypatch: pytest.MonkeyPatch, overrides: dict[str, str], message: str
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://circularlens.example")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("PROXY_SHARED_SECRET", SECRET)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    for key, value in overrides.items():
        monkeypatch.setenv(key, value)

    with pytest.raises(ValidationError, match=message):
        Settings()  # type: ignore[call-arg]


SECRET = "s" * 40


def _request(peer: str, headers: dict[str, str]) -> Request:
    scope = {
        "type": "http",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": (peer, 1234),
    }
    return Request(scope)


@pytest.mark.parametrize(
    ("headers", "secret", "expected"),
    [
        # Forwarded headers are never trusted on their own.
        ({"X-Forwarded-For": "6.6.6.6"}, None, "10.0.0.1"),
        ({"X-Client-IP": "6.6.6.6"}, None, "10.0.0.1"),
        ({"X-Client-IP": "6.6.6.6", "X-Proxy-Secret": "wrong"}, SECRET, "10.0.0.1"),
        # Through the authenticated proxy the supplied client address is used.
        ({"X-Client-IP": "203.0.113.9", "X-Proxy-Secret": SECRET}, SECRET, "203.0.113.9"),
        ({"X-Client-IP": "not-an-ip", "X-Proxy-Secret": SECRET}, SECRET, "10.0.0.1"),
    ],
)
def test_client_ip_trusts_only_the_authenticated_proxy(
    headers: dict[str, str], secret: str | None, expected: str
) -> None:
    assert client_ip(_request("10.0.0.1", headers), secret) == expected


@pytest.fixture
def proxied_app(monkeypatch: pytest.MonkeyPatch, redis):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("PROXY_SHARED_SECRET", SECRET)
    application = create_app(Settings())  # type: ignore[call-arg]
    application.state.redis = redis
    return application


async def test_api_refuses_calls_that_bypass_the_frontend_proxy(proxied_app) -> None:  # type: ignore[no-untyped-def]
    transport = ASGITransport(app=proxied_app)
    origin = {"Origin": FRONTEND_ORIGIN}
    async with AsyncClient(transport=transport, base_url="http://testserver", headers=origin) as c:
        direct = await c.get("/api/auth/me")
        health = await c.get("/api/health")
        proxied = await c.get("/api/auth/me", headers={"X-Proxy-Secret": SECRET})

    assert direct.status_code == 403
    assert health.status_code == 200
    assert proxied.status_code == 401  # reached the API; simply not signed in


async def test_rate_limit_uses_proxy_supplied_client_ip(proxied_app, redis) -> None:  # type: ignore[no-untyped-def]
    headers = {"Origin": FRONTEND_ORIGIN, "X-Proxy-Secret": SECRET, "X-Client-IP": "203.0.113.9"}
    async with AsyncClient(
        transport=ASGITransport(app=proxied_app), base_url="http://testserver", headers=headers
    ) as c:
        await c.post("/api/auth/login", json={"email": "a@example.com", "password": "x"})

    assert await redis.exists("rl:login:ip:203.0.113.9")
