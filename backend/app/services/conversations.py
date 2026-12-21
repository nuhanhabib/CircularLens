"""Conversation records. Every query is filtered by owner, on top of row-level security."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.answering.validate import VerifiedAnswer
from app.models import AnswerStatus, Conversation, Message, MessageRole

TITLE_LENGTH = 80
HISTORY_QUESTIONS = 3


async def get_conversation(
    db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> Conversation | None:
    return await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.user_id == user_id
        )
    )


async def start_conversation(db: AsyncSession, user_id: uuid.UUID, question: str) -> Conversation:
    title = question if len(question) <= TITLE_LENGTH else question[: TITLE_LENGTH - 1] + "…"
    conversation = Conversation(user_id=user_id, title=title)
    db.add(conversation)
    await db.flush()
    return conversation


async def list_conversations(
    db: AsyncSession, user_id: uuid.UUID, limit: int = 100
) -> list[Conversation]:
    result = await db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user_id)
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
    )
    return list(result)


async def list_messages(
    db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> list[Message]:
    result = await db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id, Message.user_id == user_id)
        # Both messages of an exchange share a transaction timestamp; the role enum
        # (declared user first) puts the question before its answer.
        .order_by(Message.created_at, Message.role)
    )
    return list(result)


async def recent_questions(
    db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> list[str]:
    """Only earlier questions are reused as context, not earlier answers: an answer
    can echo document text, and feeding it back would give that text a second route
    into the prompt outside the marked passage blocks."""
    result = await db.scalars(
        select(Message.content)
        .where(
            Message.conversation_id == conversation_id,
            Message.user_id == user_id,
            Message.role == MessageRole.USER,
        )
        .order_by(Message.created_at.desc())
        .limit(HISTORY_QUESTIONS)
    )
    return list(reversed(list(result)))


async def add_exchange(
    db: AsyncSession,
    conversation: Conversation,
    question: str,
    answer: VerifiedAnswer,
) -> tuple[Message, Message]:
    asked = Message(
        conversation_id=conversation.id,
        user_id=conversation.user_id,
        role=MessageRole.USER,
        content=question,
    )
    db.add(asked)
    await db.flush()
    answered = Message(
        conversation_id=conversation.id,
        user_id=conversation.user_id,
        role=MessageRole.ASSISTANT,
        content=answer.text,
        status=AnswerStatus(answer.status),
        citations=[_citation_json(c) for c in answer.citations],
    )
    db.add(answered)
    conversation.updated_at = func.now()
    await db.flush()
    await db.refresh(answered)
    await db.refresh(asked)
    await db.refresh(conversation)
    return asked, answered


def _citation_json(citation: Any) -> dict[str, Any]:
    passage = citation.passage
    return {
        "number": citation.number,
        "document_id": str(passage.document_id),
        "document_name": passage.document_name,
        "page_number": passage.page_number,
        "chunk_id": str(passage.chunk_id),
        "quote": citation.quote,
    }


async def delete_conversation(
    db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> bool:
    conversation = await get_conversation(db, user_id, conversation_id)
    if conversation is None:
        return False
    await db.delete(conversation)
    await db.flush()
    return True
