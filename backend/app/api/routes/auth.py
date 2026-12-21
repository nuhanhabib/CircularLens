from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.api.deps import AppSettings, CurrentUser, DbSession, Limiter
from app.core.client_ip import client_ip
from app.core.config import Settings
from app.schemas.auth import LoginRequest, RegisterRequest, UserOut
from app.services import auth as auth_service
from app.services.rate_limit import RateLimiter, RateLimitUnavailableError

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID_CREDENTIALS = "Invalid email or password."


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    db: DbSession,
    limiter: Limiter,
    settings: AppSettings,
) -> UserOut:
    ip = client_ip(request, settings.trusted_proxy_hops)
    await _enforce(
        limiter, "register", ip, settings.register_max_attempts, settings.register_window_seconds
    )

    try:
        user = await auth_service.create_user(db, body.email, body.password)
    except auth_service.EmailAlreadyRegisteredError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="An account with this email already exists."
        ) from None

    token = await auth_service.start_session(db, user, _session_ttl(settings))
    await db.commit()
    _set_session_cookie(response, token, settings)
    return UserOut.model_validate(user)


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    limiter: Limiter,
    settings: AppSettings,
) -> UserOut:
    ip = client_ip(request, settings.trusted_proxy_hops)
    # Two buckets: per address stops one machine spraying many accounts, per email stops
    # a distributed attack on one account.
    for key in (f"ip:{ip}", f"email:{body.email}"):
        await _enforce(
            limiter, "login", key, settings.login_max_attempts, settings.login_window_seconds
        )

    user = await auth_service.authenticate(db, body.email, body.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=INVALID_CREDENTIALS)

    token = await auth_service.start_session(db, user, _session_ttl(settings))
    await db.commit()
    await limiter.reset("login", f"email:{body.email}")
    _set_session_cookie(response, token, settings)
    return UserOut.model_validate(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request, response: Response, db: DbSession, settings: AppSettings
) -> None:
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        await auth_service.end_session(db, token)
        await db.commit()
    _clear_session_cookie(response, settings)


@router.get("/me")
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


async def _enforce(
    limiter: RateLimiter, bucket: str, key: str, limit: int, window_seconds: int
) -> None:
    try:
        result = await limiter.hit(bucket, key, limit, window_seconds)
    except RateLimitUnavailableError:
        # Fail closed: an outage must not switch off brute-force protection.
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="Service temporarily unavailable."
        ) from None
    if not result.allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts. Please try again later.",
            headers={"Retry-After": str(result.retry_after_seconds)},
        )


def _session_ttl(settings: Settings) -> timedelta:
    return timedelta(hours=settings.session_ttl_hours)


def _set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
