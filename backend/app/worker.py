"""Background ingestion worker.

    python -m app.worker

Processes queued documents until the queue is empty, then waits. Uploads push a
wake-up signal to Redis so new work starts immediately; the worker also sweeps the
queue every WORKER_SWEEP_SECONDS in case a signal was lost. Waiting is a blocking
Redis read, so an idle worker sends very few commands (cheap on Upstash's free tier)
and does not keep a serverless Postgres (Neon) awake.
"""

import asyncio
import logging
import signal

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import Settings, get_settings
from app.db.session import get_engine, get_sessionmaker
from app.ingestion.pipeline import IngestionPipeline
from app.llm.embeddings import build_embedding_provider

logger = logging.getLogger("app.worker")

WAKE_KEY = "ingest:wake"
# Each blocking read is kept short: hosted Redis services may drop long idle reads.
# One read a minute is still only ~45k commands a month.
MAX_BLOCK_SECONDS = 60


def worker_redis(settings: Settings) -> Redis:
    """A client for blocking reads. redis-py's default 5 s socket timeout would cut
    every wait short, so this one allows a little longer than the longest block."""
    return Redis.from_url(
        settings.redis_url.get_secret_value(),
        decode_responses=True,
        socket_timeout=MAX_BLOCK_SECONDS + 15,
    )


async def notify_worker(redis: Redis) -> None:
    """Best effort: if this fails, the periodic sweep picks the job up later."""
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.lpush(WAKE_KEY, "1")
            pipe.ltrim(WAKE_KEY, 0, 0)
            await pipe.execute()
    except RedisError:
        logger.warning("could not signal the ingestion worker; it will catch up on its next sweep")


class IngestionWorker:
    def __init__(self, settings: Settings, redis: Redis) -> None:
        self._settings = settings
        self._redis = redis
        self._pipeline = IngestionPipeline(
            get_sessionmaker(), settings, build_embedding_provider(settings)
        )

    async def run(self) -> None:
        logger.info("ingestion worker started")
        while True:
            try:
                while await self._pipeline.run_once():
                    pass
            except Exception:
                # Database unreachable or similar: wait and try again rather than exit.
                logger.exception("ingestion loop error")
            await self._wait_for_work()

    async def _wait_for_work(self) -> None:
        """Return when an upload signals new work or the next sweep is due."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._settings.worker_sweep_seconds
        while (remaining := deadline - loop.time()) > 0:
            block = max(1, min(MAX_BLOCK_SECONDS, int(remaining)))
            try:
                if await self._redis.blpop([WAKE_KEY], timeout=block):
                    return
            except RedisError:
                logger.warning("redis unavailable; retrying in 30 s")
                await asyncio.sleep(min(30.0, remaining))


async def _main() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    redis = worker_redis(settings)
    task = asyncio.create_task(IngestionWorker(settings, redis).run())

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, task.cancel)
    try:
        await task
    except asyncio.CancelledError:
        logger.info("ingestion worker stopping")
    finally:
        await redis.aclose()
        await get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(_main())
