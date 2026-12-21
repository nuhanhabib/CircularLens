"""Document records. Every function takes the owning user and filters by it explicitly,
in addition to the row-level security that the database enforces."""

import hashlib
import re
import unicodedata
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document, DocumentFile, DocumentPage, DocumentStatus, User

_UNSAFE_FILENAME_CHARS = re.compile(r"[\x00-\x1f\x7f/\\]")
MAX_FILENAME_LENGTH = 200


class DuplicateDocumentError(Exception):
    def __init__(self, existing_id: uuid.UUID) -> None:
        super().__init__("duplicate document")
        self.existing_id = existing_id


class DocumentLimitError(Exception):
    pass


def display_filename(raw: str | None) -> str:
    """A name that is safe to store and show. It is never used as a filesystem path."""
    name = unicodedata.normalize("NFC", raw or "")
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE_FILENAME_CHARS.sub("", name).strip() or "document.pdf"
    if len(name) > MAX_FILENAME_LENGTH:
        stem, dot, ext = name.rpartition(".")
        name = (
            stem[: MAX_FILENAME_LENGTH - len(ext) - 1] + dot + ext
            if dot
            else name[:MAX_FILENAME_LENGTH]
        )
    return name


async def create_document(
    db: AsyncSession, user: User, filename: str, data: bytes, max_documents: int
) -> Document:
    count = await db.scalar(
        select(func.count()).select_from(Document).where(Document.user_id == user.id)
    )
    if (count or 0) >= max_documents:
        raise DocumentLimitError

    digest = hashlib.sha256(data).digest()
    existing = await db.scalar(
        select(Document.id).where(Document.user_id == user.id, Document.sha256 == digest)
    )
    if existing is not None:
        raise DuplicateDocumentError(existing)

    document = Document(
        user_id=user.id, filename=display_filename(filename), byte_size=len(data), sha256=digest
    )
    db.add(document)
    await db.flush()
    db.add(DocumentFile(document_id=document.id, user_id=user.id, content=data))
    await db.flush()
    return document


async def list_documents(db: AsyncSession, user: User) -> list[Document]:
    result = await db.scalars(
        select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc())
    )
    return list(result)


async def get_document(db: AsyncSession, user: User, document_id: uuid.UUID) -> Document | None:
    return await db.scalar(
        select(Document).where(Document.id == document_id, Document.user_id == user.id)
    )


async def delete_document(db: AsyncSession, user: User, document_id: uuid.UUID) -> bool:
    document = await get_document(db, user, document_id)
    if document is None:
        return False
    await db.delete(document)  # files, pages and chunks go with it (ON DELETE CASCADE)
    await db.flush()
    return True


async def requeue_document(db: AsyncSession, user: User, document_id: uuid.UUID) -> Document | None:
    document = await get_document(db, user, document_id)
    if document is None or document.status != DocumentStatus.FAILED:
        return document
    document.status = DocumentStatus.QUEUED
    document.error_message = None
    document.attempts = 0
    await db.flush()
    return document


async def get_page_text(
    db: AsyncSession, user: User, document_id: uuid.UUID, page_number: int
) -> str | None:
    return await db.scalar(
        select(DocumentPage.text).where(
            DocumentPage.document_id == document_id,
            DocumentPage.page_number == page_number,
            DocumentPage.user_id == user.id,
        )
    )
