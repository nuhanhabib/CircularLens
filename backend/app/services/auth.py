from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    hash_password,
    hash_session_token,
    new_session_token,
    password_needs_rehash,
    verify_password,
)
from app.models import AuthSession, User, UserRole


class EmailAlreadyRegisteredError(Exception):
    pass


async def create_user(
    db: AsyncSession, email: str, password: str, role: UserRole = UserRole.USER
) -> User:
    user = User(email=email, password_hash=hash_password(password), role=role)
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise EmailAlreadyRegisteredError from exc
    return user


async def authenticate(db: AsyncSession, email: str, password: str) -> User | None:
    user = await db.scalar(select(User).where(User.email == email))
    if not verify_password(user.password_hash if user else None, password):
        return None
    if user is None or not user.is_active:
        return None
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    return user


async def start_session(db: AsyncSession, user: User, ttl: timedelta) -> str:
    """Create a session and return the raw token. Only its hash is persisted."""
    token = new_session_token()
    db.add(
        AuthSession(
            user_id=user.id,
            token_hash=hash_session_token(token),
            expires_at=datetime.now(UTC) + ttl,
        )
    )
    await db.flush()
    return token


async def user_for_token(db: AsyncSession, token: str) -> User | None:
    now = datetime.now(UTC)
    stmt = (
        select(User)
        .join(AuthSession, AuthSession.user_id == User.id)
        .where(
            AuthSession.token_hash == hash_session_token(token),
            AuthSession.expires_at > now,
            User.is_active.is_(True),
        )
    )
    return await db.scalar(stmt)


async def end_session(db: AsyncSession, token: str) -> None:
    await db.execute(delete(AuthSession).where(AuthSession.token_hash == hash_session_token(token)))


async def end_all_sessions(db: AsyncSession, user: User) -> None:
    await db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))


async def purge_expired_sessions(db: AsyncSession) -> int:
    result = await db.execute(
        delete(AuthSession).where(AuthSession.expires_at <= datetime.now(UTC))
    )
    return int(getattr(result, "rowcount", 0) or 0)
