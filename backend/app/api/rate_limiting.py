from fastapi import HTTPException, status

from app.services.rate_limit import RateLimiter, RateLimitUnavailableError


async def enforce_rate_limit(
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
