from datetime import timedelta
from decimal import Decimal

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import AdminUser, AppSettings, DbSession
from app.db.scope import scope_to_usage_admin
from app.models import UsageDaily, User
from app.schemas.admin import DayUsage, UsageOverview, UserUsage
from app.schemas.auth import UserOut
from app.services.usage import usage_day

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users")
async def list_users(
    _admin: AdminUser,
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[UserOut]:
    users = await db.scalars(select(User).order_by(User.created_at).limit(limit).offset(offset))
    return [UserOut.model_validate(u) for u in users]


@router.get("/usage")
async def usage_overview(
    admin: AdminUser,
    db: DbSession,
    settings: AppSettings,
    days: int = Query(default=7, ge=1, le=90),
) -> UsageOverview:
    """Usage and estimated cost per user and per day. Admins see totals only: the
    database still hides every user's documents and conversations from them."""
    await scope_to_usage_admin(db, admin.id)
    end = usage_day(settings)
    start = end - timedelta(days=days - 1)
    tokens = UsageDaily.input_tokens + UsageDaily.output_tokens + UsageDaily.embedding_tokens
    in_period = UsageDaily.day.between(start, end)

    per_user = await db.execute(
        select(
            User.id,
            User.email,
            func.sum(UsageDaily.questions),
            func.sum(UsageDaily.input_tokens),
            func.sum(UsageDaily.output_tokens),
            func.sum(UsageDaily.embedding_tokens),
            func.sum(tokens),
            func.sum(UsageDaily.cost_usd),
        )
        .join(User, User.id == UsageDaily.user_id)
        .where(in_period)
        .group_by(User.id, User.email)
        .order_by(func.sum(UsageDaily.cost_usd).desc())
    )
    by_user = [
        UserUsage(
            user_id=row[0],
            email=row[1],
            questions=int(row[2]),
            input_tokens=int(row[3]),
            output_tokens=int(row[4]),
            embedding_tokens=int(row[5]),
            tokens=int(row[6]),
            cost_usd=f"{row[7]:.6f}",
        )
        for row in per_user.all()
    ]

    per_day = await db.execute(
        select(
            UsageDaily.day,
            func.sum(UsageDaily.questions),
            func.sum(tokens),
            func.sum(UsageDaily.cost_usd),
        )
        .where(in_period)
        .group_by(UsageDaily.day)
        .order_by(UsageDaily.day.desc())
    )
    by_day = [
        DayUsage(day=row[0], questions=int(row[1]), tokens=int(row[2]), cost_usd=f"{row[3]:.6f}")
        for row in per_day.all()
    ]

    return UsageOverview(
        start=start,
        end=end,
        timezone=settings.usage_timezone,
        daily_token_limit=settings.daily_token_limit,
        questions=sum(u.questions for u in by_user),
        tokens=sum(u.tokens for u in by_user),
        cost_usd=f"{sum((Decimal(u.cost_usd) for u in by_user), Decimal(0)):.6f}",
        by_user=by_user,
        by_day=by_day,
    )
