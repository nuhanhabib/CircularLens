"""Hybrid retrieval over a user's chunks.

Two searches run side by side:
  * vector similarity (pgvector, cosine distance) finds passages that mean the same
    thing as the question even when the wording differs, including across English and
    Bangla;
  * full-text search (Postgres tsvector) finds passages that share exact words, which
    matters for circular numbers, section numbers and defined terms that embeddings
    tend to blur.
The two ranked lists are merged with reciprocal rank fusion, which needs no tuning of
score scales, then re-ranked so passages containing the question's numbers rise.
"""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from sqlalchemy import Select, func, literal_column, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, Document, DocumentStatus

# Reciprocal rank fusion constant; 60 is the value from the original paper and the
# common default.
RRF_K = 60
# Added per number from the question found in a passage ("Circular No. 12", "2024").
NUMBER_MATCH_BONUS = 1 / (RRF_K + 1)

_NUMBER = re.compile(r"[0-9\u09e6-\u09ef]+(?:[.,/][0-9\u09e6-\u09ef]+)*")

# Words that match almost every passage. Full-text search ORs the question's terms,
# so these would otherwise drown out the meaningful ones.
STOPWORDS = frozenset(
    """a about an and any are as at be been by can could do does for from has have how i
    if in into is it its may me might must my no not of on or our shall should so than
    that the their them then there these they this those to under upon was we were what
    when where which who whom why will with would you your
    কি কী কে কত কোন কোথায় কখন কেন কিভাবে কীভাবে এবং ও বা এর এ এই সেই যে যা হয় হবে
    ছিল আছে করা করে জন্য থেকে দিয়ে নিয়ে প্রতি সম্পর্কে""".split()  # noqa: SIM905
)

_pgvector_supports_iterative_scan: bool | None = None


@dataclass(frozen=True)
class Passage:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_name: str
    page_number: int
    content: str
    score: float = 0.0


async def hybrid_search(
    db: AsyncSession,
    user_id: uuid.UUID,
    question: str,
    query_vector: list[float],
    *,
    candidates: int,
    limit: int,
    document_ids: Sequence[uuid.UUID] | None = None,
) -> list[Passage]:
    await _tune_vector_search(db)
    vector_hits = await _vector_search(db, user_id, query_vector, candidates, document_ids)
    keyword_hits = await _keyword_search(db, user_id, question, candidates, document_ids)
    merged = reciprocal_rank_fusion([vector_hits, keyword_hits])
    return rerank(merged, question)[:limit]


def reciprocal_rank_fusion(rankings: Sequence[Sequence[Passage]]) -> list[Passage]:
    scores: dict[uuid.UUID, float] = {}
    passages: dict[uuid.UUID, Passage] = {}
    for ranking in rankings:
        for rank, passage in enumerate(ranking, start=1):
            scores[passage.chunk_id] = scores.get(passage.chunk_id, 0.0) + 1 / (RRF_K + rank)
            passages.setdefault(passage.chunk_id, passage)
    fused = [replace(passages[cid], score=score) for cid, score in scores.items()]
    return sorted(fused, key=lambda p: p.score, reverse=True)


def rerank(passages: list[Passage], question: str) -> list[Passage]:
    numbers = set(_NUMBER.findall(question))
    if not numbers:
        return passages
    boosted = [
        replace(
            p, score=p.score + NUMBER_MATCH_BONUS * len(numbers & set(_NUMBER.findall(p.content)))
        )
        for p in passages
    ]
    return sorted(boosted, key=lambda p: p.score, reverse=True)


# Columns: chunk id, document id, document name, page number, content.
PassageSelect = Select[uuid.UUID, uuid.UUID, str, int, str]


def _passage(row: Any) -> Passage:
    return Passage(
        chunk_id=row[0],
        document_id=row[1],
        document_name=row[2],
        page_number=row[3],
        content=row[4],
    )


def _base_query(user_id: uuid.UUID, document_ids: Sequence[uuid.UUID] | None) -> PassageSelect:
    query: PassageSelect = (
        select(Chunk.id, Chunk.document_id, Document.filename, Chunk.page_number, Chunk.content)
        .join(Document, Document.id == Chunk.document_id)
        # Explicit user filter, in addition to row-level security.
        .where(Chunk.user_id == user_id, Document.status == DocumentStatus.READY)
    )
    if document_ids:
        query = query.where(Chunk.document_id.in_(document_ids))
    return query


async def _vector_search(
    db: AsyncSession,
    user_id: uuid.UUID,
    query_vector: list[float],
    candidates: int,
    document_ids: Sequence[uuid.UUID] | None,
) -> list[Passage]:
    query = (
        _base_query(user_id, document_ids)
        .order_by(Chunk.embedding.cosine_distance(query_vector))
        .limit(candidates)
    )
    return [_passage(row) for row in (await db.execute(query)).all()]


async def _keyword_search(
    db: AsyncSession,
    user_id: uuid.UUID,
    question: str,
    candidates: int,
    document_ids: Sequence[uuid.UUID] | None,
) -> list[Passage]:
    terms = await _search_terms(db, question)
    if not terms:
        return []
    # Terms come from Postgres's own tokenizer and are quoted, so the expression is
    # always a valid tsquery whatever the question contains.
    expression = " | ".join("'" + term.replace("'", "''") + "'" for term in terms)
    tsquery = func.to_tsquery(literal_column("'simple'"), expression)
    rank = func.ts_rank_cd(Chunk.search_vector, tsquery, 32)
    query = (
        _base_query(user_id, document_ids)
        .where(Chunk.search_vector.op("@@")(tsquery))
        .order_by(rank.desc())
        .limit(candidates)
    )
    return [_passage(row) for row in (await db.execute(query)).all()]


async def _search_terms(db: AsyncSession, question: str) -> list[str]:
    """The question's words, split exactly as the index splits passages."""
    lexemes = await db.scalars(
        select(func.unnest(func.tsvector_to_array(func.to_tsvector("simple", question))))
    )
    return [t for t in lexemes if len(t) > 1 and t not in STOPWORDS]


async def _tune_vector_search(db: AsyncSession) -> None:
    """Make filtered HNSW searches return enough rows.

    The HNSW index is shared by all users, and rows for other users are filtered out
    after the index scan. pgvector 0.8 can keep scanning until enough rows survive the
    filter ("iterative scan"); older versions only allow a larger candidate list.
    """
    global _pgvector_supports_iterative_scan
    if _pgvector_supports_iterative_scan is None:
        version = await db.scalar(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        )
        parts = tuple(int(p) for p in str(version or "0").split(".")[:2] if p.isdigit())
        _pgvector_supports_iterative_scan = parts >= (0, 8)

    await db.execute(text("SET LOCAL hnsw.ef_search = 200"))
    if _pgvector_supports_iterative_scan:
        await db.execute(text("SET LOCAL hnsw.iterative_scan = 'relaxed_order'"))
