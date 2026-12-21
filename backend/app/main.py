import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis

from app.api.routes import admin, auth, health
from app.core.config import Settings, get_settings
from app.core.middleware import (
    OriginCheckMiddleware,
    ProxySecretMiddleware,
    SecurityHeadersMiddleware,
)
from app.db.session import get_engine


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.redis = Redis.from_url(
            settings.redis_url.get_secret_value(), decode_responses=True
        )
        try:
            yield
        finally:
            await app.state.redis.aclose()
            await get_engine().dispose()

    # Interactive docs reveal the full API surface; keep them out of production.
    docs_enabled = not settings.is_production
    app = FastAPI(
        title="CircularLens API",
        debug=False,
        lifespan=lifespan,
        docs_url="/api/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs_enabled else None,
    )

    # Starlette runs the last-added middleware first, so this list reads inside-out.
    app.add_middleware(OriginCheckMiddleware, allowed_origin=settings.frontend_origin)
    if settings.proxy_secret:
        app.add_middleware(ProxySecretMiddleware, secret=settings.proxy_secret)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
        max_age=600,
    )
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.is_production)

    app.state.settings = settings
    app.add_exception_handler(RequestValidationError, _validation_error_handler)

    for router in (health.router, auth.router, admin.router):
        app.include_router(router, prefix="/api")
    return app


async def _validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # FastAPI's default response echoes the submitted input, which can include passwords.
    assert isinstance(exc, RequestValidationError)
    errors = [
        {"loc": list(err.get("loc", ())), "msg": err.get("msg", ""), "type": err.get("type", "")}
        for err in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": errors})


app = create_app()
