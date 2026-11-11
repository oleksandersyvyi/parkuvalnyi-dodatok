from datetime import datetime, timedelta
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.errors import ApiError, unauthorized
from app.security import verify_password


class LoginAccount(Protocol):
    password_hash: str | None
    failed_login_attempts: int
    locked_until: datetime | None
    last_login_at: datetime | None


async def authenticate(
    session: AsyncSession,
    settings: Settings,
    account: LoginAccount | None,
    password: str,
    now: datetime,
) -> LoginAccount:
    if account is not None and account.locked_until is not None and account.locked_until > now:
        await verify_password(password, None)
        raise ApiError(423, "account_locked")
    if not await verify_password(password, account.password_hash if account else None):
        if account is not None:
            account.failed_login_attempts += 1
            if account.failed_login_attempts >= settings.max_failed_logins:
                account.failed_login_attempts = 0
                account.locked_until = now + timedelta(minutes=settings.login_lock_minutes)
            await session.commit()
        raise unauthorized("invalid_credentials")
    assert account is not None
    account.failed_login_attempts = 0
    account.locked_until = None
    account.last_login_at = now
    return account
