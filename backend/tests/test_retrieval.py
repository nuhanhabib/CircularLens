import uuid

from httpx import AsyncClient

from app.db.scope import scope_to_user
from app.db.session import get_sessionmaker
from app.llm.embeddings import FakeEmbeddingProvider
from app.retrieval.search import Passage, hybrid_search, reciprocal_rank_fusion, rerank
from tests.conftest import drain, register, upload
from tests.pdf_factory import CIRCULAR_PAGES, make_pdf

EMBEDDER = FakeEmbeddingProvider()


async def search(user_id: uuid.UUID, question: str, **kwargs) -> list[Passage]:  # type: ignore[no-untyped-def]
    vector = (await EMBEDDER.embed_query(question)).vectors[0]
    async with get_sessionmaker()() as db:
        await scope_to_user(db, user_id)
        return await hybrid_search(db, user_id, question, vector, candidates=20, limit=5, **kwargs)


async def ready_upload(client: AsyncClient, pipeline, pages=CIRCULAR_PAGES) -> dict:  # type: ignore[no-untyped-def,type-arg]
    doc = await upload(client, make_pdf(pages))
    await drain(pipeline)
    return doc


async def test_finds_the_page_that_answers_the_question(client: AsyncClient, pipeline) -> None:  # type: ignore[no-untyped-def]
    user = await register(client, "u@example.com")
    await ready_upload(client, pipeline)

    results = await search(uuid.UUID(user["id"]), "What must dealers verify: the admission letter?")

    assert results[0].page_number == 2
    assert results[0].document_name.endswith(".pdf")


async def test_search_is_limited_to_the_users_own_chunks(make_client, pipeline) -> None:  # type: ignore[no-untyped-def]
    alice, bob = await make_client(), await make_client()
    await register(alice, "alice@example.com")
    bob_user = await register(bob, "bob@example.com")
    await ready_upload(alice, pipeline)

    assert await search(uuid.UUID(bob_user["id"]), "remittance of education fees") == []


async def test_search_can_be_restricted_to_chosen_documents(client: AsyncClient, pipeline) -> None:  # type: ignore[no-untyped-def]
    user = await register(client, "u@example.com")
    first = await ready_upload(client, pipeline)
    await ready_upload(client, pipeline, [["Tax notice: VAT returns are due monthly."]])

    results = await search(
        uuid.UUID(user["id"]), "VAT returns due", document_ids=[uuid.UUID(first["id"])]
    )

    assert results and all(str(r.document_id) == first["id"] for r in results)


async def test_documents_still_processing_are_not_searched(client: AsyncClient, pipeline) -> None:  # type: ignore[no-untyped-def]
    user = await register(client, "u@example.com")
    await upload(client, make_pdf(CIRCULAR_PAGES))  # queued, never processed

    assert await search(uuid.UUID(user["id"]), "education fees") == []


async def test_keyword_search_handles_bangla(client: AsyncClient, pipeline) -> None:  # type: ignore[no-untyped-def]
    # The test PDF font only draws Latin text, so Bangla chunks are inserted through
    # the normal pipeline by monkeypatching the parser output.
    from app.ingestion import pipeline as pipeline_module

    user = await register(client, "u@example.com")
    bangla_pages = ["রেমিট্যান্সের সীমা বাড়ানো হয়েছে।", "শিক্ষা ফি পাঠানোর নিয়ম।"]
    original = pipeline_module.extract_pages
    pipeline_module.extract_pages = lambda data, limits: bangla_pages
    try:
        await ready_upload(client, pipeline)
    finally:
        pipeline_module.extract_pages = original

    results = await search(uuid.UUID(user["id"]), "শিক্ষা ফি কত?")

    assert results[0].page_number == 2


def _p(name: str, content: str = "") -> Passage:
    return Passage(uuid.uuid5(uuid.NAMESPACE_DNS, name), uuid.uuid4(), "d.pdf", 1, content)


def test_rank_fusion_rewards_passages_found_by_both_searches() -> None:
    a, b, c = _p("a"), _p("b"), _p("c")
    fused = reciprocal_rank_fusion([[a, b], [c, b]])
    assert fused[0].chunk_id == b.chunk_id


def test_rerank_lifts_passages_containing_the_questions_numbers() -> None:
    plain, numbered = _p("plain", "Circular about remittance."), _p("num", "FE Circular No. 12.")
    ranked = rerank(reciprocal_rank_fusion([[plain, numbered]]), "What does circular 12 say?")
    assert ranked[0].chunk_id == numbered.chunk_id
