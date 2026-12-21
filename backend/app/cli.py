"""Operational commands.

    python -m app.cli create-admin --email admin@example.com

The password is read from an interactive prompt so it never lands in shell history.
"""

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import select

from app.db.session import get_engine, get_sessionmaker
from app.models import User, UserRole
from app.schemas.auth import RegisterRequest
from app.services.auth import create_user, purge_expired_sessions


async def _create_admin(email: str) -> int:
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat password: "):
        print("Passwords do not match.", file=sys.stderr)
        return 1
    request = RegisterRequest(email=email, password=password)

    async with get_sessionmaker()() as db:
        existing = await db.scalar(select(User).where(User.email == request.email))
        if existing is not None:
            existing.role = UserRole.ADMIN
            print(f"Promoted existing user {request.email} to admin.")
        else:
            await create_user(db, request.email, request.password, role=UserRole.ADMIN)
            print(f"Created admin {request.email}.")
        await db.commit()
    await get_engine().dispose()
    return 0


async def _purge_sessions() -> int:
    async with get_sessionmaker()() as db:
        removed = await purge_expired_sessions(db)
        await db.commit()
    await get_engine().dispose()
    print(f"Removed {removed} expired sessions.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="create or promote an admin account")
    admin.add_argument("--email", required=True)
    commands.add_parser("purge-sessions", help="delete expired login sessions")

    args = parser.parse_args()
    if args.command == "create-admin":
        return asyncio.run(_create_admin(args.email))
    return asyncio.run(_purge_sessions())


if __name__ == "__main__":
    raise SystemExit(main())
