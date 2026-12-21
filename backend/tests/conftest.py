import os

# Settings are read at import time, so the test environment is configured first.
os.environ.setdefault(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5432/circularlens_test"
)
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ.pop("MIGRATION_DATABASE_URL", None)
os.environ.setdefault("TEST_REDIS_URL", "redis://127.0.0.1:6379/15")
os.environ["REDIS_URL"] = os.environ["TEST_REDIS_URL"]
os.environ["ENVIRONMENT"] = "test"
os.environ["FRONTEND_ORIGIN"] = "http://localhost:3000"
os.environ["COOKIE_SECURE"] = "false"
os.environ["LOGIN_MAX_ATTEMPTS"] = "5"
os.environ.pop("PROXY_SHARED_SECRET", None)

from collections.abc import AsyncIterator
from pathlib import Path

import psycopg
import pytest
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from alembic import command
from app.db.session import get_sessionmaker
from app.main import create_app
from app.models import UserRole
from app.services.auth import create_user

FRONTEND_ORIGIN = os.environ["FRONTEND_ORIGIN"]
BACKEND_DIR = Path(__file__).resolve().parent.parent
PASSWORD = "correct horse battery staple"


def _ensure_test_database() -> None:
    url = os.environ["DATABASE_URL"]
    base, _, name = url.rpartition("/")
    with psycopg.connect(f"{base}/postgres", autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{name}"')


@pytest.fixture(scope="session", autouse=True)
def _migrated_database() -> None:
    _ensure_test_database()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    command.downgrade(config, "base")
    command.upgrade(config, "head")


@pytest.fixture(scope="session")
async def redis() -> AsyncIterator[Redis]:
    client = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    yield client
    await client.aclose()


@pytest.fixture(autouse=True)
async def _clean_state(redis: Redis) -> AsyncIterator[None]:
    yield
    await redis.flushdb()
    async with get_sessionmaker()() as db:
        await db.execute(text("TRUNCATE users CASCADE"))
        await db.commit()


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


@pytest.fixture
def app(redis: Redis):  # type: ignore[no-untyped-def]
    application = create_app()
    # httpx's ASGI transport does not run lifespan events, so wire Redis directly.
    application.state.redis = redis
    return application


@pytest.fixture
async def client(app) -> AsyncIterator[AsyncClient]:  # type: ignore[no-untyped-def]
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
        headers={"Origin": FRONTEND_ORIGIN},
    ) as c:
        yield c


@pytest.fixture
async def make_client(app):  # type: ignore[no-untyped-def]
    """Factory for extra independent clients (separate cookie jars)."""
    clients: list[AsyncClient] = []

    async def factory() -> AsyncClient:
        c = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
            headers={"Origin": FRONTEND_ORIGIN},
        )
        clients.append(c)
        return c

    yield factory
    for c in clients:
        await c.aclose()


async def register(client: AsyncClient, email: str, password: str = PASSWORD) -> dict:  # type: ignore[type-arg]
    response = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


@pytest.fixture
async def admin_client(make_client, db: AsyncSession) -> AsyncClient:  # type: ignore[no-untyped-def]
    await create_user(db, "admin@example.com", PASSWORD, role=UserRole.ADMIN)
    await db.commit()
    c = await make_client()
    response = await c.post(
        "/api/auth/login", json={"email": "admin@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200
    return c  # type: ignore[no-any-return]
