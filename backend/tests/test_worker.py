import asyncio

from httpx import AsyncClient
from redis.asyncio import Redis

from app.core.config import get_settings
from app.worker import WAKE_KEY, IngestionWorker, notify_worker, worker_redis
from tests.conftest import register, upload
from tests.pdf_factory import CIRCULAR_PAGES, make_pdf


async def test_worker_processes_an_upload_as_soon_as_it_is_signalled(
    client: AsyncClient, redis: Redis
) -> None:
    settings = get_settings().model_copy(update={"worker_sweep_seconds": 3600})
    blocking = worker_redis(settings)
    task = asyncio.create_task(IngestionWorker(settings, blocking).run())
    try:
        await register(client, "u@example.com")
        await asyncio.sleep(0.5)  # let the worker drain the empty queue and start waiting
        doc = await upload(client, make_pdf(CIRCULAR_PAGES))

        for _ in range(100):
            status = (await client.get(f"/api/documents/{doc['id']}")).json()["status"]
            if status == "ready":
                break
            await asyncio.sleep(0.2)
        assert status == "ready"
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await blocking.aclose()


async def test_wake_signal_does_not_pile_up(redis: Redis) -> None:
    for _ in range(10):
        await notify_worker(redis)
    assert await redis.llen(WAKE_KEY) == 1


async def test_waits_longer_than_the_default_socket_timeout() -> None:
    settings = get_settings()
    blocking = worker_redis(settings)
    try:
        # redis-py's default 5 s socket timeout would raise here.
        assert await blocking.blpop(["nothing-here"], timeout=6) is None
    finally:
        await blocking.aclose()
