import uuid

from httpx import AsyncClient
from sqlalchemy import func, select, text

from app.db.scope import scope_to_usage_admin
from app.db.session import get_sessionmaker
from app.llm.answers import FakeAnswerProvider
from app.models import Chunk, Conversation, Document, DocumentPage, Message, UsageDaily
from tests.conftest import ask, drain, register, upload, use_answer_provider
from tests.pdf_factory import CIRCULAR_PAGES, make_pdf


async def _active_user(client: AsyncClient, email: str, app, pipeline) -> dict:  # type: ignore[no-untyped-def,type-arg]
    user = await register(client, email)
    await upload(client, make_pdf(CIRCULAR_PAGES))
    await drain(pipeline)
    use_answer_provider(app, FakeAnswerProvider())
    await ask(client, "What is the limit for remittance of education fees abroad?")
    return user


async def test_admin_sees_usage_for_every_user(admin_client, make_client, app, pipeline) -> None:  # type: ignore[no-untyped-def]
    alice, bob = await make_client(), await make_client()
    await _active_user(alice, "alice@example.com", app, pipeline)
    await _active_user(bob, "bob@example.com", app, pipeline)

    overview = (await admin_client.get("/api/admin/usage?days=7")).json()

    emails = {u["email"] for u in overview["by_user"]}
    assert emails == {"alice@example.com", "bob@example.com"}
    assert overview["questions"] == 2
    assert overview["tokens"] == sum(u["tokens"] for u in overview["by_user"]) > 0
    assert len(overview["by_day"]) == 1
    assert overview["timezone"] == "Asia/Dhaka"


async def test_usage_overview_is_admin_only(client: AsyncClient) -> None:
    await register(client, "regular@example.com")
    assert (await client.get("/api/admin/usage")).status_code == 403


async def test_usage_overview_validates_the_period(admin_client) -> None:  # type: ignore[no-untyped-def]
    assert (await admin_client.get("/api/admin/usage?days=0")).status_code == 422
    assert (await admin_client.get("/api/admin/usage?days=91")).status_code == 422


async def test_admin_scope_reveals_usage_but_no_content(make_client, app, pipeline) -> None:  # type: ignore[no-untyped-def]
    alice = await make_client()
    await _active_user(alice, "alice@example.com", app, pipeline)
    admin_id = uuid.uuid4()  # the policy depends on the scope, not on who the admin is

    async with get_sessionmaker()() as db:
        await scope_to_usage_admin(db, admin_id)
        assert (await db.scalar(select(func.count()).select_from(UsageDaily)) or 0) > 0
        for model in (Document, DocumentPage, Chunk, Conversation, Message):
            assert await db.scalar(select(func.count()).select_from(model)) == 0
        # Read only: other users' usage cannot be changed from this scope.
        updated = await db.execute(text("UPDATE usage_daily SET questions = 999"))
        assert updated.rowcount == 0  # type: ignore[attr-defined]
