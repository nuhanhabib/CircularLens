import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models import DocumentStatus


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    status: DocumentStatus
    error_message: str | None
    byte_size: int
    page_count: int | None
    chunk_count: int
    created_at: datetime
    processed_at: datetime | None
