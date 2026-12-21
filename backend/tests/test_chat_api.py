import json
import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient

from app.llm.answers import FakeAnswerProvider, GenerationError
from tests.conftest import (
    ScriptedAnswerProvider,
    ask,
    drain,
    register,
    superuser_execute,
    upload,
    use_answer_provider,
)
from tests.pdf_factory import CIRCULAR_PAGES, make_pdf

LIMIT_QUESTION = "What is the limit for remittance of education fees abroad?"


@pytest.fixture
async def ready(client: AsyncClient, app, pipeline) -> dict:  # type: ignore[no-untyped-def,type-arg]
    await register(client, "u@example.com")
    doc = await upload(client, make_pdf(CIRCULAR_PAGES), "FE Circular 12.pdf")
    await drain(pipeline)
    use_answer_provider(app, FakeAnswerProvider())
    return doc


async def test_answer_cites_document_page_and_passage(client: AsyncClient, ready) -> None:  # type: ignore[no-untyped-def]
    body = await ask(client, LIMIT_QUESTION)

    answer = body["answer"]
    assert answer["role"] == "assistant"
    assert answer["status"] == "answered"
    assert "USD 50,000" in answer["content"]
    assert "[1]" in answer["content"]
    [citation] = answer["citations"]
    assert citation["number"] == 1
    assert citation["document_name"] == "FE Circular 12.pdf"
    assert citation["document_id"] == ready["id"]
    assert citation["page_number"] == 1
    assert "USD 50,000" in citation["quote"]


async def test_question_outside_the_documents_is_not_found(client: AsyncClient, ready) -> None:  # type: ignore[no-untyped-def]
    answer = (await ask(client, "What is the capital of France?"))["answer"]

    assert answer["status"] == "not_found"
    assert answer["content"] == "Not found in your documents."
    assert answer["citations"] == []


async def test_without_documents_the_model_is_not_called(client: AsyncClient, app) -> None:  # type: ignore[no-untyped-def]
    await register(client, "u@example.com")
    provider = ScriptedAnswerProvider()  # would fail if asked for output
    use_answer_provider(app, provider)

    answer = (await ask(client, LIMIT_QUESTION))["answer"]

    assert answer["status"] == "not_found"
    assert provider.prompts == []


async def test_conversation_history_is_saved(client: AsyncClient, ready) -> None:  # type: ignore[no-untyped-def]
    first = await ask(client, LIMIT_QUESTION)
    conversation_id = first["conversation"]["id"]
    await ask(
        client,
        "What must dealers verify about the admission letter?",
        conversation_id=conversation_id,
    )

    listed = (await client.get("/api/conversations")).json()
    detail = (await client.get(f"/api/conversations/{conversation_id}")).json()

    assert [c["id"] for c in listed] == [conversation_id]
    assert detail["title"] == LIMIT_QUESTION
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]
    assert detail["messages"][3]["citations"][0]["page_number"] == 2


async def test_follow_up_questions_carry_earlier_questions_but_not_answers(
    client: AsyncClient, app, ready
) -> None:  # type: ignore[no-untyped-def]
    first = await ask(client, LIMIT_QUESTION)
    provider = ScriptedAnswerProvider(
        json.dumps({"status": "not_found", "answer": "", "citations": []})
    )
    use_answer_provider(app, provider)

    await ask(client, "And for students?", conversation_id=first["conversation"]["id"])

    prompt = provider.prompts[0]
    assert LIMIT_QUESTION in prompt.split("Earlier questions")[1]
    assert first["answer"]["content"] not in prompt


async def test_conversations_can_be_deleted(client: AsyncClient, ready) -> None:  # type: ignore[no-untyped-def]
    conversation_id = (await ask(client, LIMIT_QUESTION))["conversation"]["id"]

    assert (await client.delete(f"/api/conversations/{conversation_id}")).status_code == 204
    assert (await client.get(f"/api/conversations/{conversation_id}")).status_code == 404
    assert superuser_execute("SELECT count(*) FROM messages")[0][0] == 0


async def test_conversations_are_private(make_client, app, pipeline) -> None:  # type: ignore[no-untyped-def]
    alice, bob = await make_client(), await make_client()
    await register(alice, "alice@example.com")
    await register(bob, "bob@example.com")
    await upload(alice, make_pdf(CIRCULAR_PAGES))
    await drain(pipeline)
    use_answer_provider(app, FakeAnswerProvider())
    conversation_id = (await ask(alice, LIMIT_QUESTION))["conversation"]["id"]

    assert (await bob.get("/api/conversations")).json() == []
    assert (await bob.get(f"/api/conversations/{conversation_id}")).status_code == 404
    assert (await bob.delete(f"/api/conversations/{conversation_id}")).status_code == 404
    await ask(bob, "Anything?", expect=404, conversation_id=conversation_id)
    # Bob's own question cannot reach Alice's documents either.
    assert (await ask(bob, LIMIT_QUESTION))["answer"]["status"] == "not_found"


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({"question": "   "}, 422),
        ({"question": "x" * 1001}, 422),
        ({"question": "ok", "role": "system"}, 422),
        ({"question": "ok", "document_ids": ["not-a-uuid"]}, 422),
    ],
)
async def test_invalid_questions_are_rejected(client: AsyncClient, ready, payload, status) -> None:  # type: ignore[no-untyped-def]
    assert (await client.post("/api/chat", json=payload)).status_code == status


async def test_questions_are_rate_limited(client: AsyncClient, ready) -> None:  # type: ignore[no-untyped-def]
    for _ in range(5):  # conftest sets QUESTION_MAX_ATTEMPTS=5
        await ask(client, "What is the capital of France?")
    await ask(client, "One more?", expect=429)


async def test_daily_token_limit_blocks_further_questions(client: AsyncClient, ready) -> None:  # type: ignore[no-untyped-def]
    superuser_execute(
        "INSERT INTO usage_daily (user_id, day, input_tokens) "
        "SELECT id, (now() AT TIME ZONE 'Asia/Dhaka')::date, 200000 FROM users "
        "ON CONFLICT (user_id, day) DO UPDATE SET input_tokens = 200000"
    )

    body = await ask(client, LIMIT_QUESTION, expect=429)

    assert "today's usage limit" in body["detail"]


async def test_usage_is_counted_per_day(client: AsyncClient, ready) -> None:  # type: ignore[no-untyped-def]
    after_upload = (await client.get("/api/usage/today")).json()
    await ask(client, LIMIT_QUESTION)
    after_question = (await client.get("/api/usage/today")).json()

    assert after_upload["tokens_used"] > 0  # embedding the uploaded document
    assert after_upload["questions"] == 0
    assert after_question["questions"] == 1
    assert after_question["tokens_used"] > after_upload["tokens_used"]
    assert Decimal(after_question["cost_usd"]) > Decimal(after_upload["cost_usd"])
    assert after_question["token_limit"] == 200_000


async def test_model_failure_returns_503_and_saves_nothing(client: AsyncClient, app, ready) -> None:  # type: ignore[no-untyped-def]
    class Broken:
        model_name = "broken"

        async def generate_json(self, *args):  # type: ignore[no-untyped-def]
            raise GenerationError("down")

    use_answer_provider(app, Broken())

    await ask(client, LIMIT_QUESTION, expect=503)

    assert (await client.get("/api/conversations")).json() == []


async def test_invalid_model_json_is_retried_once(client: AsyncClient, app, ready) -> None:  # type: ignore[no-untyped-def]
    valid = json.dumps({"status": "not_found", "answer": "", "citations": []})
    use_answer_provider(app, ScriptedAnswerProvider("{oops", valid))
    assert (await ask(client, LIMIT_QUESTION))["answer"]["status"] == "not_found"

    use_answer_provider(app, ScriptedAnswerProvider("{oops", "still not json"))
    await ask(client, LIMIT_QUESTION, expect=503)


async def test_page_text_for_a_citation(client: AsyncClient, ready) -> None:  # type: ignore[no-untyped-def]
    page = (await client.get(f"/api/documents/{ready['id']}/pages/2")).json()

    assert page["page_number"] == 2
    assert page["page_count"] == 3
    assert page["document_name"] == "FE Circular 12.pdf"
    assert "admission letter" in page["text"]
    assert (await client.get(f"/api/documents/{ready['id']}/pages/4")).status_code == 404


async def test_page_text_is_private(make_client, client: AsyncClient, ready) -> None:  # type: ignore[no-untyped-def]
    other = await make_client()
    await register(other, "other@example.com")

    response = await other.get(f"/api/documents/{ready['id']}/pages/1")

    assert response.status_code == 404


async def test_unknown_conversation_returns_404(client: AsyncClient, ready) -> None:  # type: ignore[no-untyped-def]
    await ask(client, "Anything?", expect=404, conversation_id=str(uuid.uuid4()))
