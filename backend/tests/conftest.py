import os
from urllib.parse import urlsplit, urlunsplit

# Settings are read at import time, so the test environment is configured first.
os.environ.setdefault(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5432/circularlens_test"
)
TEST_APP_ROLE = "circularlens_test_app"


def _with_credentials(url: str, user: str, password: str) -> str:
    parts = urlsplit(url)
    host = parts.hostname or "localhost"
    netloc = f"{user}:{password}@{host}" + (f":{parts.port}" if parts.port else "")
    return urlunsplit(parts._replace(netloc=netloc))


# Migrations and test housekeeping run as the superuser. The application itself runs as
# an ordinary role, as in production: superusers bypass row-level security, so testing
# as one would hide exactly the bugs the isolation tests look for.
SUPERUSER_URL = os.environ["TEST_DATABASE_URL"]
os.environ["MIGRATION_DATABASE_URL"] = SUPERUSER_URL
os.environ["DATABASE_URL"] = _with_credentials(SUPERUSER_URL, TEST_APP_ROLE, TEST_APP_ROLE)
os.environ.setdefault("TEST_REDIS_URL", "redis://127.0.0.1:6379/15")
os.environ["REDIS_URL"] = os.environ["TEST_REDIS_URL"]
os.environ["ENVIRONMENT"] = "test"
os.environ["FRONTEND_ORIGIN"] = "http://localhost:3000"
os.environ["COOKIE_SECURE"] = "false"
os.environ["LOGIN_MAX_ATTEMPTS"] = "5"
os.environ["UPLOAD_MAX_ATTEMPTS"] = "5"
os.environ["QUESTION_MAX_ATTEMPTS"] = "5"
os.environ["MAX_UPLOAD_MB"] = "1"
os.environ["LLM_PROVIDER"] = "fake"
os.environ["PARSE_TIMEOUT_SECONDS"] = "20"
for _name in ("PROXY_SHARED_SECRET", "GEMINI_API_KEY", "WORKER_IN_PROCESS"):
    os.environ.pop(_name, None)

from collections.abc import AsyncIterator
from pathlib import Path

import psycopg
import pytest
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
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
    base, _, name = SUPERUSER_URL.rpartition("/")
    with psycopg.connect(f"{base}/postgres", autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{name}"')
        role = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (TEST_APP_ROLE,))
        if not role.fetchone():
            conn.execute(
                f"CREATE ROLE {TEST_APP_ROLE} LOGIN NOSUPERUSER NOBYPASSRLS "
                f"PASSWORD '{TEST_APP_ROLE}'"
            )


def _grant_app_role() -> None:
    with psycopg.connect(SUPERUSER_URL, autocommit=True) as conn:
        conn.execute(f"GRANT USAGE ON SCHEMA public TO {TEST_APP_ROLE}")
        conn.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public "
            f"TO {TEST_APP_ROLE}"
        )
        conn.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {TEST_APP_ROLE}")


def superuser_execute(sql: str, params: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
    """Run SQL outside the application's role and row-level security."""
    with psycopg.connect(SUPERUSER_URL, autocommit=True) as conn:
        cursor = conn.execute(sql, params)
        return cursor.fetchall() if cursor.description else []


@pytest.fixture(scope="session", autouse=True)
def _migrated_database() -> None:
    _ensure_test_database()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    _grant_app_role()


@pytest.fixture(scope="session")
async def redis() -> AsyncIterator[Redis]:
    client = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    yield client
    await client.aclose()


@pytest.fixture(autouse=True)
async def _clean_state(redis: Redis) -> AsyncIterator[None]:
    yield
    await redis.flushdb()
    superuser_execute("TRUNCATE users CASCADE")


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


@pytest.fixture
def pipeline():  # type: ignore[no-untyped-def]
    from app.core.config import get_settings
    from app.ingestion.pipeline import IngestionPipeline
    from app.llm.embeddings import FakeEmbeddingProvider

    return IngestionPipeline(get_sessionmaker(), get_settings(), FakeEmbeddingProvider())


async def upload(
    client: AsyncClient, data: bytes, filename: str = "circular.pdf", expect: int = 202
) -> dict:  # type: ignore[type-arg]
    response = await client.post(
        "/api/documents", files={"file": (filename, data, "application/pdf")}
    )
    assert response.status_code == expect, response.text
    return response.json()  # type: ignore[no-any-return]


async def drain(pipeline) -> None:  # type: ignore[no-untyped-def]
    while await pipeline.run_once():
        pass


class ScriptedAnswerProvider:
    """Returns prepared model outputs in order, and records what it was sent."""

    model_name = "scripted"

    def __init__(self, *outputs: str) -> None:
        self._outputs = list(outputs)
        self.prompts: list[str] = []
        self.systems: list[str] = []

    async def generate_json(self, system, prompt, schema):  # type: ignore[no-untyped-def]
        from app.llm.answers import GenerationResult

        self.systems.append(system)
        self.prompts.append(prompt)
        return GenerationResult(self._outputs.pop(0), input_tokens=1000, output_tokens=100)


def use_answer_provider(app, provider) -> None:  # type: ignore[no-untyped-def]
    from app.answering.service import AnswerService
    from app.core.config import get_settings
    from app.llm.embeddings import FakeEmbeddingProvider

    app.state.answer_service = AnswerService(get_settings(), FakeEmbeddingProvider(), provider)


async def ask(client: AsyncClient, question: str, expect: int = 200, **extra: object) -> dict:  # type: ignore[type-arg]
    response = await client.post("/api/chat", json={"question": question, **extra})
    assert response.status_code == expect, response.text
    return response.json()  # type: ignore[no-any-return]
