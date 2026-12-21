import uuid
from datetime import date

from pydantic import BaseModel


class UserUsage(BaseModel):
    user_id: uuid.UUID
    email: str
    questions: int
    input_tokens: int
    output_tokens: int
    embedding_tokens: int
    tokens: int
    cost_usd: str


class DayUsage(BaseModel):
    day: date
    questions: int
    tokens: int
    cost_usd: str


class UsageOverview(BaseModel):
    start: date
    end: date
    timezone: str
    daily_token_limit: int
    questions: int
    tokens: int
    cost_usd: str
    by_user: list[UserUsage]
    by_day: list[DayUsage]
