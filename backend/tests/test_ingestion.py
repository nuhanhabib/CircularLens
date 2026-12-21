from datetime import UTC, datetime, timedelta

from httpx import AsyncClient

from app.ingestion.pipeline import GAVE_UP_MESSAGE, NO_TEXT_MESSAGE
from tests.conftest import drain, register, superuser_execute, upload
from tests.pdf_factory import CIRCULAR_PAGES, make_encrypted_pdf, make_pdf


async def _status(client: AsyncClient, doc_id: str) -> dict:  # type: ignore[type-arg]
    return (await client.get(f"/api/documents/{doc_id}")).json()  # type: ignore[no-any-return]


async def test_document_is_parsed_chunked_and_embedded(client: AsyncClient, pipeline) -> None:  # type: ignore[no-untyped-def]
    await register(client, "u@example.com")
    doc = await upload(client, make_pdf(CIRCULAR_PAGES))

    await drain(pipeline)

    result = await _status(client, doc["id"])
    assert result["status"] == "ready"
    assert result["page_count"] == 3
    assert result["chunk_count"] >= 3
    assert result["processed_at"] is not None

    rows = superuser_execute(
        "SELECT page_number, content, vector_dims(embedding), search_vector IS NOT NULL "
        "FROM chunks WHERE document_id = %s ORDER BY chunk_index",
        (doc["id"],),
    )
    assert {r[0] for r in rows} == {1, 2, 3}
    assert all(r[2] == 768 and r[3] for r in rows)
    first_page = " ".join(r[1] for r in rows if r[0] == 1)
    assert "USD 50,000" in first_page
    # Running header and page numbers are removed before chunking.
    assert "BANGLADESH BANK" not in first_page
    assert "Page 1 of 3" not in first_page


async def test_page_text_is_kept_for_showing_citations(client: AsyncClient, pipeline) -> None:  # type: ignore[no-untyped-def]
    await register(client, "u@example.com")
    doc = await upload(client, make_pdf(CIRCULAR_PAGES))
    await drain(pipeline)

    pages = superuser_execute(
        "SELECT page_number, text FROM document_pages WHERE document_id = %s ORDER BY 1",
        (doc["id"],),
    )
    assert [p[0] for p in pages] == [1, 2, 3]
    assert "admission letter" in str(pages[1][1])


async def test_full_text_search_vector_matches_words(client: AsyncClient, pipeline) -> None:  # type: ignore[no-untyped-def]
    await register(client, "u@example.com")
    doc = await upload(client, make_pdf(CIRCULAR_PAGES))
    await drain(pipeline)

    hits = superuser_execute(
        "SELECT page_number FROM chunks WHERE document_id = %s "
        "AND search_vector @@ plainto_tsquery('simple', 'admission invoice')",
        (doc["id"],),
    )
    assert [h[0] for h in hits] == [2]


async def test_pdf_without_text_fails_with_a_clear_reason(client: AsyncClient, pipeline) -> None:  # type: ignore[no-untyped-def]
    await register(client, "u@example.com")
    doc = await upload(client, make_pdf([[], []]))

    await drain(pipeline)

    result = await _status(client, doc["id"])
    assert result["status"] == "failed"
    assert result["error_message"] == NO_TEXT_MESSAGE


async def test_password_protected_pdf_fails_with_a_clear_reason(
    client: AsyncClient, pipeline
) -> None:  # type: ignore[no-untyped-def]
    await register(client, "u@example.com")
    doc = await upload(client, make_encrypted_pdf(CIRCULAR_PAGES, "secret"))

    await drain(pipeline)

    assert "password-protected" in (await _status(client, doc["id"]))["error_message"]


async def test_failed_document_can_be_retried(client: AsyncClient, pipeline) -> None:  # type: ignore[no-untyped-def]
    await register(client, "u@example.com")
    doc = await upload(client, make_pdf([[]]))
    await drain(pipeline)
    assert (await _status(client, doc["id"]))["status"] == "failed"

    retried = await client.post(f"/api/documents/{doc['id']}/retry")

    assert retried.status_code == 202
    assert retried.json()["status"] == "queued"
    assert retried.json()["error_message"] is None


async def test_reprocessing_replaces_previous_chunks(client: AsyncClient, pipeline) -> None:  # type: ignore[no-untyped-def]
    await register(client, "u@example.com")
    doc = await upload(client, make_pdf(CIRCULAR_PAGES))
    await drain(pipeline)
    before = superuser_execute("SELECT count(*) FROM chunks")[0][0]

    superuser_execute("UPDATE documents SET status = 'queued' WHERE id = %s", (doc["id"],))
    await drain(pipeline)

    assert superuser_execute("SELECT count(*) FROM chunks")[0][0] == before


async def test_job_abandoned_by_a_crashed_worker_is_picked_up_again(
    client: AsyncClient, pipeline
) -> None:  # type: ignore[no-untyped-def]
    await register(client, "u@example.com")
    doc = await upload(client, make_pdf(CIRCULAR_PAGES))
    long_ago = datetime.now(UTC) - timedelta(days=1)
    superuser_execute(
        "UPDATE documents SET status = 'processing', attempts = 1, processing_started_at = %s "
        "WHERE id = %s",
        (long_ago, doc["id"]),
    )

    await drain(pipeline)

    assert (await _status(client, doc["id"]))["status"] == "ready"


async def test_job_that_keeps_crashing_is_eventually_failed(client: AsyncClient, pipeline) -> None:  # type: ignore[no-untyped-def]
    await register(client, "u@example.com")
    doc = await upload(client, make_pdf(CIRCULAR_PAGES))
    long_ago = datetime.now(UTC) - timedelta(days=1)
    superuser_execute(
        "UPDATE documents SET status = 'processing', attempts = 3, processing_started_at = %s "
        "WHERE id = %s",
        (long_ago, doc["id"]),
    )

    await drain(pipeline)

    result = await _status(client, doc["id"])
    assert result["status"] == "failed"
    assert result["error_message"] == GAVE_UP_MESSAGE


async def test_a_job_in_progress_is_not_claimed_twice(client: AsyncClient, pipeline) -> None:  # type: ignore[no-untyped-def]
    await register(client, "u@example.com")
    doc = await upload(client, make_pdf(CIRCULAR_PAGES))
    superuser_execute(
        "UPDATE documents SET status = 'processing', attempts = 1, processing_started_at = now() "
        "WHERE id = %s",
        (doc["id"],),
    )

    assert await pipeline.run_once() is False
