from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuthSession, User
from tests.conftest import PASSWORD, register


async def test_register_sets_httponly_session_cookie(client: AsyncClient) -> None:
    response = await client.post(
        "/api/auth/register", json={"email": "Asha@Example.com", "password": PASSWORD}
    )

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "asha@example.com"
    assert body["role"] == "user"
    assert "password" not in response.text
    cookie_header = response.headers["set-cookie"].lower()
    assert "httponly" in cookie_header
    assert "samesite=lax" in cookie_header

    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "asha@example.com"


async def test_password_is_stored_as_argon2id_hash(client: AsyncClient, db: AsyncSession) -> None:
    await register(client, "hash@example.com")

    user = await db.scalar(select(User).where(User.email == "hash@example.com"))
    assert user is not None
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash


async def test_session_token_is_stored_only_as_hash(client: AsyncClient, db: AsyncSession) -> None:
    await register(client, "token@example.com")
    raw_token = client.cookies.get("cl_session")
    assert raw_token

    stored = (await db.scalars(select(AuthSession.token_hash))).all()
    assert len(stored) == 1
    assert raw_token.encode() not in stored[0]
    assert len(stored[0]) == 32


async def test_duplicate_email_is_rejected(client: AsyncClient, make_client) -> None:  # type: ignore[no-untyped-def]
    await register(client, "dup@example.com")
    other = await make_client()

    response = await other.post(
        "/api/auth/register", json={"email": "DUP@example.com", "password": PASSWORD}
    )

    assert response.status_code == 409


async def test_short_password_is_rejected_without_echoing_input(client: AsyncClient) -> None:
    secret = "short-pw"
    response = await client.post(
        "/api/auth/register", json={"email": "weak@example.com", "password": secret}
    )

    assert response.status_code == 422
    assert secret not in response.text


async def test_unknown_fields_are_rejected(client: AsyncClient) -> None:
    response = await client.post(
        "/api/auth/register",
        json={"email": "role@example.com", "password": PASSWORD, "role": "admin"},
    )

    assert response.status_code == 422


async def test_login_errors_do_not_reveal_whether_account_exists(
    client: AsyncClient, make_client
) -> None:  # type: ignore[no-untyped-def]
    await register(client, "known@example.com")
    anon = await make_client()

    wrong_password = await anon.post(
        "/api/auth/login", json={"email": "known@example.com", "password": "not the password"}
    )
    unknown_user = await anon.post(
        "/api/auth/login", json={"email": "nobody@example.com", "password": "not the password"}
    )

    assert wrong_password.status_code == unknown_user.status_code == 401
    assert wrong_password.json() == unknown_user.json()


async def test_login_succeeds_with_correct_password(client: AsyncClient, make_client) -> None:  # type: ignore[no-untyped-def]
    await register(client, "login@example.com")
    fresh = await make_client()

    response = await fresh.post(
        "/api/auth/login", json={"email": "LOGIN@example.com", "password": PASSWORD}
    )

    assert response.status_code == 200
    assert (await fresh.get("/api/auth/me")).status_code == 200


async def test_logout_revokes_session_on_server(client: AsyncClient) -> None:
    await register(client, "logout@example.com")
    stolen_token = client.cookies.get("cl_session")

    assert (await client.post("/api/auth/logout")).status_code == 204

    client.cookies.set("cl_session", stolen_token)
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_expired_session_is_rejected(client: AsyncClient, db: AsyncSession) -> None:
    await register(client, "expired@example.com")
    await db.execute(
        update(AuthSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    await db.commit()

    assert (await client.get("/api/auth/me")).status_code == 401


async def test_deactivated_user_loses_access(
    client: AsyncClient, make_client, db: AsyncSession
) -> None:  # type: ignore[no-untyped-def]
    await register(client, "inactive@example.com")
    await db.execute(update(User).values(is_active=False))
    await db.commit()

    assert (await client.get("/api/auth/me")).status_code == 401
    fresh = await make_client()
    login = await fresh.post(
        "/api/auth/login", json={"email": "inactive@example.com", "password": PASSWORD}
    )
    assert login.status_code == 401


async def test_me_requires_authentication(client: AsyncClient) -> None:
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_forged_cookie_is_rejected(client: AsyncClient) -> None:
    client.cookies.set("cl_session", "forged-token-value")
    assert (await client.get("/api/auth/me")).status_code == 401
