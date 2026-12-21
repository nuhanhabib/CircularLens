"""Proof that one user's documents, pages and chunks are invisible to everyone else,
both through the API and directly at the database (row-level security)."""

import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.db.scope import scope_to_user
from app.db.session import get_sessionmaker
from app.models import Chunk, Document, DocumentFile, DocumentPage
from tests.conftest import drain, register, superuser_execute, upload
from tests.pdf_factory import CIRCULAR_PAGES, make_pdf


@pytest.fixture
async def two_users(make_client, pipeline):  # type: ignore[no-untyped-def]
    alice, bob = await make_client(), await make_client()
    alice_user = await register(alice, "alice@example.com")
    bob_user = await register(bob, "bob@example.com")
    doc = await upload(alice, make_pdf(CIRCULAR_PAGES))
    await drain(pipeline)
    return alice, bob, doc, uuid.UUID(alice_user["id"]), uuid.UUID(bob_user["id"])


async def test_other_users_cannot_see_list_or_open_a_document(two_users) -> None:  # type: ignore[no-untyped-def]
    alice, bob, doc, *_ = two_users

    assert (await bob.get("/api/documents")).json() == []
    assert (await bob.get(f"/api/documents/{doc['id']}")).status_code == 404
    assert len((await alice.get("/api/documents")).json()) == 1


async def test_other_users_cannot_delete_or_retry_a_document(two_users) -> None:  # type: ignore[no-untyped-def]
    alice, bob, doc, *_ = two_users

    assert (await bob.delete(f"/api/documents/{doc['id']}")).status_code == 404
    assert (await bob.post(f"/api/documents/{doc['id']}/retry")).status_code == 404
    assert (await alice.get(f"/api/documents/{doc['id']}")).json()["status"] == "ready"


async def test_same_file_uploaded_by_two_users_stays_separate(two_users) -> None:  # type: ignore[no-untyped-def]
    alice, bob, doc, *_ = two_users

    bob_doc = await upload(bob, make_pdf(CIRCULAR_PAGES))

    assert bob_doc["id"] != doc["id"]
    assert [d["id"] for d in (await alice.get("/api/documents")).json()] == [doc["id"]]


@pytest.mark.parametrize("model", [Document, DocumentFile, DocumentPage, Chunk])
async def test_database_hides_other_users_rows_even_without_a_filter(two_users, model) -> None:  # type: ignore[no-untyped-def]
    *_, alice_id, bob_id = two_users

    async with get_sessionmaker()() as db:
        await scope_to_user(db, bob_id)
        # Deliberately no WHERE user_id = ...: the policy must still apply.
        assert await db.scalar(select(func.count()).select_from(model)) == 0

    async with get_sessionmaker()() as db:
        await scope_to_user(db, alice_id)
        assert (await db.scalar(select(func.count()).select_from(model)) or 0) > 0


async def test_unscoped_connections_see_no_user_content(two_users) -> None:  # type: ignore[no-untyped-def]
    async with get_sessionmaker()() as db:
        assert await db.scalar(text("SELECT count(*) FROM chunks")) == 0
        assert await db.scalar(text("SELECT count(*) FROM documents")) == 0
    assert superuser_execute("SELECT count(*) FROM chunks")[0][0] > 0


async def test_scope_does_not_leak_into_the_next_transaction(two_users) -> None:  # type: ignore[no-untyped-def]
    *_, alice_id, _ = two_users
    async with get_sessionmaker()() as db:
        await scope_to_user(db, alice_id)
        assert (await db.scalar(text("SELECT count(*) FROM documents"))) == 1
        await db.commit()
        # A new transaction on the same session is scoped again by the session hook.
        assert (await db.scalar(text("SELECT count(*) FROM documents"))) == 1

    # A fresh session (likely the same pooled connection) starts with no access.
    async with get_sessionmaker()() as db:
        assert await db.scalar(text("SELECT current_setting('app.user_id', true)")) in (None, "")
        assert await db.scalar(text("SELECT count(*) FROM documents")) == 0


async def test_cannot_write_rows_for_another_user(two_users) -> None:  # type: ignore[no-untyped-def]
    _, _, doc, alice_id, bob_id = two_users

    async with get_sessionmaker()() as db:
        await scope_to_user(db, bob_id)
        db.add(
            DocumentPage(
                document_id=uuid.UUID(doc["id"]), page_number=99, user_id=alice_id, text="x"
            )
        )
        with pytest.raises(DBAPIError, match="row-level security"):
            await db.flush()


async def test_cannot_update_or_delete_another_users_rows(two_users) -> None:  # type: ignore[no-untyped-def]
    *_, bob_id = two_users

    async with get_sessionmaker()() as db:
        await scope_to_user(db, bob_id)
        updated = await db.execute(text("UPDATE documents SET filename = 'hijacked'"))
        deleted = await db.execute(text("DELETE FROM chunks"))
        await db.commit()

    assert updated.rowcount == 0  # type: ignore[attr-defined]
    assert deleted.rowcount == 0  # type: ignore[attr-defined]
    assert superuser_execute("SELECT filename FROM documents")[0][0] != "hijacked"


async def test_app_role_cannot_switch_off_row_level_security() -> None:
    async with get_sessionmaker()() as db:
        with pytest.raises(DBAPIError):
            await db.execute(text("ALTER TABLE chunks DISABLE ROW LEVEL SECURITY"))


async def test_conversations_messages_and_usage_are_hidden_at_the_database(two_users, app) -> None:  # type: ignore[no-untyped-def]
    from app.llm.answers import FakeAnswerProvider
    from app.models import Conversation, Message, UsageDaily
    from tests.conftest import ask, use_answer_provider

    alice, _, _, alice_id, bob_id = two_users
    use_answer_provider(app, FakeAnswerProvider())
    await ask(alice, "What is the limit for remittance of education fees?")

    for model in (Conversation, Message, UsageDaily):
        async with get_sessionmaker()() as db:
            await scope_to_user(db, bob_id)
            assert await db.scalar(select(func.count()).select_from(model)) == 0
        async with get_sessionmaker()() as db:
            await scope_to_user(db, alice_id)
            assert (await db.scalar(select(func.count()).select_from(model)) or 0) > 0
