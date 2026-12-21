import logging
from dataclasses import dataclass

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


class RateLimitUnavailableError(Exception):
    """Raised when the limiter cannot reach Redis. Callers fail closed."""


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    retry_after_seconds: int


class RateLimiter:
    """Fixed-window counter in Redis.

    A fixed window is coarser than a sliding log but needs one round trip and one key
    per caller, which keeps Upstash free-tier command usage low.
    """

    def __init__(self, redis: Redis, prefix: str = "rl") -> None:
        self._redis = redis
        self._prefix = prefix

    async def hit(self, bucket: str, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        redis_key = f"{self._prefix}:{bucket}:{key}"
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(redis_key)
                pipe.expire(redis_key, window_seconds, nx=True)
                pipe.ttl(redis_key)
                count, _, ttl = await pipe.execute()
        except RedisError as exc:
            logger.error("rate limiter unavailable: %s", type(exc).__name__)
            raise RateLimitUnavailableError from exc

        if int(count) > limit:
            return RateLimitResult(allowed=False, retry_after_seconds=max(int(ttl), 1))
        return RateLimitResult(allowed=True, retry_after_seconds=0)

    async def reset(self, bucket: str, key: str) -> None:
        try:
            await self._redis.delete(f"{self._prefix}:{bucket}:{key}")
        except RedisError:
            logger.warning("could not reset rate limit bucket %s", bucket)
