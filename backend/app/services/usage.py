"""Token and cost accounting per user per day, and the daily limit."""

import math
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import UsageDaily

_MILLION = Decimal(1_000_000)


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    embedding_tokens: int = 0

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens + self.embedding_tokens


def estimate_tokens(text: str) -> int:
    """Rough count for when a provider does not report usage. Bangla script uses more
    tokens per character than English, so this errs on the high side for both."""
    return max(1, math.ceil(len(text) / 3))


def estimate_cost(settings: Settings, usage: TokenUsage) -> Decimal:
    cost = (
        Decimal(usage.input_tokens) * settings.answer_input_price_per_mtok
        + Decimal(usage.output_tokens) * settings.answer_output_price_per_mtok
        + Decimal(usage.embedding_tokens) * settings.embedding_price_per_mtok
    ) / _MILLION
    return cost.quantize(Decimal("0.000001"))


def usage_day(settings: Settings, now: datetime | None = None) -> date:
    return (now or datetime.now(settings.usage_zone)).astimezone(settings.usage_zone).date()


def next_reset(settings: Settings, now: datetime | None = None) -> datetime:
    day = usage_day(settings, now)
    return datetime.combine(day + timedelta(days=1), datetime.min.time(), settings.usage_zone)


async def record_usage(
    db: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    usage: TokenUsage,
    *,
    questions: int = 0,
) -> None:
    """Add to today's totals. Atomic, so concurrent requests cannot lose updates."""
    if usage.total == 0 and questions == 0:
        return
    values = {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "embedding_tokens": usage.embedding_tokens,
        "questions": questions,
        "cost_usd": estimate_cost(settings, usage),
    }
    statement = insert(UsageDaily).values(user_id=user_id, day=usage_day(settings), **values)
    statement = statement.on_conflict_do_update(
        index_elements=[UsageDaily.user_id, UsageDaily.day],
        set_={name: getattr(UsageDaily, name) + statement.excluded[name] for name in values},
    )
    await db.execute(statement)


async def usage_today(db: AsyncSession, settings: Settings, user_id: uuid.UUID) -> UsageDaily:
    row = await db.scalar(
        select(UsageDaily).where(
            UsageDaily.user_id == user_id, UsageDaily.day == usage_day(settings)
        )
    )
    return row or UsageDaily(
        user_id=user_id,
        day=usage_day(settings),
        input_tokens=0,
        output_tokens=0,
        embedding_tokens=0,
        questions=0,
        cost_usd=Decimal(0),
    )


def tokens_used(row: UsageDaily) -> int:
    return int(row.input_tokens) + int(row.output_tokens) + int(row.embedding_tokens)
