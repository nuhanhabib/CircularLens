"""Turning a queued document into searchable chunks.

Postgres is the job queue: a document row in status "queued" is a job. Workers claim
one with FOR UPDATE SKIP LOCKED, so several workers never take the same document, and
a job is never lost if a wake-up signal is. A document stuck in "processing" (its
worker died) is claimed again after a grace period, up to a maximum number of attempts.
"""

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.scope import scope_to_user, scope_to_worker
from app.ingestion.chunking import chunk_pages
from app.ingestion.pdf import ParseLimits, PdfError, extract_pages
from app.ingestion.text import clean_pages
from app.llm.embeddings import EmbeddingError, EmbeddingProvider
from app.models import Chunk, Document, DocumentFile, DocumentPage, DocumentStatus
from app.services.usage import TokenUsage, estimate_tokens, record_usage

logger = logging.getLogger(__name__)

# Below this much text in the whole file, assume a scan without a text layer.
MIN_TEXT_CHARS = 20

NO_TEXT_MESSAGE = (
    "No text could be found in this PDF. Scanned documents without a text layer are not "
    "supported yet."
)
EMBEDDING_FAILED_MESSAGE = "The document could not be indexed right now. Please try again later."
UNEXPECTED_MESSAGE = "The document could not be processed."
GAVE_UP_MESSAGE = "Processing did not finish after several attempts."

_CLAIM_SQL = text(
    """
    WITH next AS (
        SELECT id FROM documents
        WHERE status = 'queued'
           OR (status = 'processing'
               AND processing_started_at < now() - make_interval(secs => :stale_seconds))
        ORDER BY created_at
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    UPDATE documents AS d
    SET status = 'processing', attempts = d.attempts + 1,
        processing_started_at = now(), error_message = NULL, updated_at = now()
    FROM next
    WHERE d.id = next.id
    RETURNING d.id, d.user_id, d.attempts
    """
)


@dataclass(frozen=True)
class ClaimedJob:
    document_id: uuid.UUID
    user_id: uuid.UUID
    attempt: int


class IngestionFailure(Exception):
    """Processing failed for a reason that can be shown to the document's owner."""


async def claim_next(db: AsyncSession, stale_seconds: int) -> ClaimedJob | None:
    await scope_to_worker(db)
    row = (await db.execute(_CLAIM_SQL, {"stale_seconds": stale_seconds})).first()
    await db.commit()
    return ClaimedJob(row.id, row.user_id, row.attempts) if row else None


class IngestionPipeline:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        embedder: EmbeddingProvider,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._settings = settings
        self._embedder = embedder
        self._limits = ParseLimits(
            max_pages=settings.max_pages,
            timeout_seconds=settings.parse_timeout_seconds,
            memory_mb=settings.parse_memory_mb,
        )

    @property
    def stale_after_seconds(self) -> int:
        # Long enough for parsing plus embedding a large document.
        return self._settings.parse_timeout_seconds * 4 + 600

    async def run_once(self) -> bool:
        """Claim and process one document. Returns False when the queue is empty."""
        async with self._sessionmaker() as db:
            job = await claim_next(db, self.stale_after_seconds)
        if job is None:
            return False

        if job.attempt > self._settings.worker_max_attempts:
            await self._mark_failed(job, GAVE_UP_MESSAGE)
            return True

        await self.process(job)
        return True

    async def process(self, job: ClaimedJob) -> None:
        """Process one document, recording failure on the document itself."""
        try:
            await self._process(job)
        except IngestionFailure as exc:
            await self._mark_failed(job, str(exc))
        except Exception:
            logger.exception("ingestion crashed for document %s", job.document_id)
            await self._mark_failed(job, UNEXPECTED_MESSAGE)

    async def _process(self, job: ClaimedJob) -> None:
        data = await self._load_file(job)
        try:
            raw_pages = await asyncio.to_thread(extract_pages, data, self._limits)
        except PdfError as exc:
            raise IngestionFailure(str(exc)) from exc

        pages = clean_pages(raw_pages)
        if sum(len(p) for p in pages) < MIN_TEXT_CHARS:
            raise IngestionFailure(NO_TEXT_MESSAGE)

        chunks = chunk_pages(pages)
        # The embedding call can be slow; no database transaction is held open meanwhile.
        try:
            result = await self._embedder.embed_documents([c.content for c in chunks])
        except EmbeddingError as exc:
            raise IngestionFailure(EMBEDDING_FAILED_MESSAGE) from exc

        async with self._sessionmaker() as db:
            await scope_to_user(db, job.user_id)
            document = await db.get(Document, job.document_id)
            if document is None:  # deleted while it was being processed
                return
            # Replace anything left by an earlier, interrupted attempt.
            await db.execute(delete(Chunk).where(Chunk.document_id == document.id))
            await db.execute(delete(DocumentPage).where(DocumentPage.document_id == document.id))
            db.add_all(
                DocumentPage(document_id=document.id, user_id=job.user_id, page_number=n, text=t)
                for n, t in enumerate(pages, start=1)
            )
            db.add_all(
                Chunk(
                    document_id=document.id,
                    user_id=job.user_id,
                    chunk_index=i,
                    page_number=chunk.page_number,
                    content=chunk.content,
                    embedding=vector,
                )
                for i, (chunk, vector) in enumerate(zip(chunks, result.vectors, strict=True))
            )
            document.status = DocumentStatus.READY
            document.page_count = len(pages)
            document.chunk_count = len(chunks)
            document.embedding_model = self._embedder.model_name
            document.processed_at = datetime.now(UTC)
            embedded_tokens = result.input_tokens or sum(estimate_tokens(c.content) for c in chunks)
            await record_usage(
                db, self._settings, job.user_id, TokenUsage(embedding_tokens=embedded_tokens)
            )
            await db.commit()
        logger.info(
            "document %s ready: %d pages, %d chunks", job.document_id, len(pages), len(chunks)
        )

    async def _load_file(self, job: ClaimedJob) -> bytes:
        async with self._sessionmaker() as db:
            await scope_to_user(db, job.user_id)
            data = await db.scalar(
                select(DocumentFile.content).where(DocumentFile.document_id == job.document_id)
            )
        if data is None:
            raise IngestionFailure(UNEXPECTED_MESSAGE)
        return data

    async def _mark_failed(self, job: ClaimedJob, message: str) -> None:
        async with self._sessionmaker() as db:
            await scope_to_user(db, job.user_id)
            document = await db.get(Document, job.document_id)
            if document is not None:
                document.status = DocumentStatus.FAILED
                document.error_message = message[:500]
                await db.commit()
        logger.info("document %s failed: %s", job.document_id, message)
