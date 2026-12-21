from httpx import AsyncClient

from tests.conftest import register


async def test_each_session_resolves_only_to_its_own_user(make_client) -> None:  # type: ignore[no-untyped-def]
    alice, bob = await make_client(), await make_client()
    await register(alice, "alice@example.com")
    await register(bob, "bob@example.com")

    assert (await alice.get("/api/auth/me")).json()["email"] == "alice@example.com"
    assert (await bob.get("/api/auth/me")).json()["email"] == "bob@example.com"


async def test_logging_out_one_user_does_not_affect_another(make_client) -> None:  # type: ignore[no-untyped-def]
    alice, bob = await make_client(), await make_client()
    await register(alice, "alice@example.com")
    await register(bob, "bob@example.com")

    await alice.post("/api/auth/logout")

    assert (await alice.get("/api/auth/me")).status_code == 401
    assert (await bob.get("/api/auth/me")).status_code == 200


async def test_admin_routes_require_authentication(client: AsyncClient) -> None:
    assert (await client.get("/api/admin/users")).status_code == 401


async def test_admin_routes_reject_regular_users(client: AsyncClient) -> None:
    await register(client, "regular@example.com")

    assert (await client.get("/api/admin/users")).status_code == 403


async def test_admin_can_list_users(admin_client: AsyncClient, client: AsyncClient) -> None:
    await register(client, "listed@example.com")

    response = await admin_client.get("/api/admin/users")

    assert response.status_code == 200
    emails = {u["email"] for u in response.json()}
    assert emails == {"admin@example.com", "listed@example.com"}
    assert all("password_hash" not in u for u in response.json())
