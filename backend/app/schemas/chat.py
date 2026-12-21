import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import AnswerStatus, MessageRole


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=4000)
    conversation_id: uuid.UUID | None = None
    # Restrict the search to these documents; all ready documents when omitted.
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)

    @field_validator("question")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Question must not be empty")
        return value


class CitationOut(BaseModel):
    number: int
    document_id: uuid.UUID
    document_name: str
    page_number: int
    chunk_id: uuid.UUID
    quote: str


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: MessageRole
    content: str
    status: AnswerStatus | None
    citations: list[CitationOut] = Field(default_factory=list)
    created_at: datetime

    @field_validator("citations", mode="before")
    @classmethod
    def _none_to_empty(cls, value: Any) -> Any:
        return value or []


class ConversationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    updated_at: datetime


class ConversationOut(ConversationSummary):
    messages: list[MessageOut]


class AskResponse(BaseModel):
    conversation: ConversationSummary
    question: MessageOut
    answer: MessageOut


class UsageOut(BaseModel):
    day: str
    tokens_used: int
    token_limit: int
    questions: int
    cost_usd: str
    resets_at: datetime


class PageOut(BaseModel):
    document_id: uuid.UUID
    document_name: str
    page_number: int
    page_count: int
    text: str
