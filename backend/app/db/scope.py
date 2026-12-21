"""Per-transaction scoping for Postgres row-level security.

Tables holding user content only show rows whose user_id matches the transaction
setting app.user_id (see migration 0002). Every transaction opened by a scoped session
sets it first, so a query that forgets its own user filter still cannot read or write
another user's rows. Application queries filter by user as well; this is the backstop.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, SessionTransaction

_SCOPE_KEY = "rls_scope"
_SET_SCOPE_SQL = (
    "SELECT set_config('app.user_id', %(user_id)s, true), "
    "set_config('app.worker', %(worker)s, true), "
    "set_config('app.usage_admin', %(usage_admin)s, true)"
)


@dataclass(frozen=True)
class RlsScope:
    user_id: uuid.UUID | None = None
    worker: bool = False
    # Read access to every user's usage totals (and nothing else), for admins.
    usage_admin: bool = False

    def params(self) -> dict[str, str]:
        return {
            "user_id": str(self.user_id) if self.user_id else "",
            "worker": "on" if self.worker else "off",
            "usage_admin": "on" if self.usage_admin else "off",
        }


@event.listens_for(Session, "after_begin")
def _apply_scope(
    session: Session, _transaction: SessionTransaction, connection: Connection
) -> None:
    scope: RlsScope | None = session.info.get(_SCOPE_KEY)
    if scope is not None:
        # Transaction-local (third argument true): nothing survives on the pooled
        # connection once this transaction ends.
        connection.exec_driver_sql(_SET_SCOPE_SQL, scope.params())


async def apply_scope(db: AsyncSession, scope: RlsScope) -> None:
    """Scope this session's current and future transactions."""
    db.info[_SCOPE_KEY] = scope
    if db.in_transaction():
        params: dict[str, Any] = scope.params()
        await db.execute(
            text(
                "SELECT set_config('app.user_id', :user_id, true), "
                "set_config('app.worker', :worker, true), "
                "set_config('app.usage_admin', :usage_admin, true)"
            ),
            params,
        )


async def scope_to_user(db: AsyncSession, user_id: uuid.UUID) -> None:
    await apply_scope(db, RlsScope(user_id=user_id))


async def scope_to_usage_admin(db: AsyncSession, admin_id: uuid.UUID) -> None:
    """The admin's own rows, plus read access to all usage totals. Callers must have
    checked that the user is an admin."""
    await apply_scope(db, RlsScope(user_id=admin_id, usage_admin=True))


async def scope_to_worker(db: AsyncSession) -> None:
    """Cross-user visibility, used only by the ingestion worker to claim jobs."""
    await apply_scope(db, RlsScope(worker=True))
