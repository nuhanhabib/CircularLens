import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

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
    production = create_app(Settings())  # type: ignore[call-arg]

    paths = {getattr(route, "path", "") for route in production.routes}
    assert "/api/docs" not in paths
    assert "/api/openapi.json" not in paths


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"COOKIE_SECURE": "false"}, "COOKIE_SECURE"),
        ({"FRONTEND_ORIGIN": "http://circularlens.example"}, "https"),
    ],
)
def test_unsafe_production_settings_are_refused(
    monkeypatch: pytest.MonkeyPatch, overrides: dict[str, str], message: str
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://circularlens.example")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    for key, value in overrides.items():
        monkeypatch.setenv(key, value)

    with pytest.raises(ValidationError, match=message):
        Settings()  # type: ignore[call-arg]


class _FakeRequest:
    def __init__(self, peer: str, forwarded: str | None) -> None:
        self.client = type("Client", (), {"host": peer})()
        self.headers = {"x-forwarded-for": forwarded} if forwarded else {}


@pytest.mark.parametrize(
    ("hops", "forwarded", "expected"),
    [
        (0, "1.1.1.1", "10.0.0.1"),  # proxies not trusted: header ignored
        (1, "6.6.6.6, 2.2.2.2", "2.2.2.2"),  # spoofed left entry ignored
        (2, "6.6.6.6, 2.2.2.2, 3.3.3.3", "2.2.2.2"),
        (2, "3.3.3.3", "10.0.0.1"),  # fewer entries than proxies: fall back to peer
    ],
)
def test_client_ip_trusts_only_configured_proxies(hops: int, forwarded: str, expected: str) -> None:
    request = _FakeRequest("10.0.0.1", forwarded)
    assert client_ip(request, hops) == expected  # type: ignore[arg-type]
