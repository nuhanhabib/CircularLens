import logging
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app.core.client_ip import is_from_trusted_proxy

logger = logging.getLogger("app.request")

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# The API only ever returns JSON, so the policy can deny everything.
API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"

CallNext = Callable[[Request], Awaitable[Response]]


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Outermost layer: assigns a request id, turns unexpected errors into a generic
    500 (the stack trace goes to logs, never to the client) and adds security headers
    to every response."""

    def __init__(self, app: ASGIApp, *, hsts: bool) -> None:
        super().__init__(app)
        self._hsts = hsts

    async def dispatch(self, request: Request, call_next: CallNext) -> Response:
        request_id = uuid.uuid4().hex
        request.state.request_id = request_id
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled error request_id=%s path=%s", request_id, request.url.path)
            response = JSONResponse(
                status_code=500,
                content={"detail": "Internal server error.", "request_id": request_id},
            )

        headers = response.headers
        headers["X-Request-ID"] = request_id
        headers["Content-Security-Policy"] = API_CSP
        headers["X-Content-Type-Options"] = "nosniff"
        headers["X-Frame-Options"] = "DENY"
        headers["Referrer-Policy"] = "no-referrer"
        headers["Cross-Origin-Opener-Policy"] = "same-origin"
        headers["Cross-Origin-Resource-Policy"] = "same-site"
        headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        headers.setdefault("Cache-Control", "no-store")
        if self._hsts:
            headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return response


class OriginCheckMiddleware(BaseHTTPMiddleware):
    """CSRF defence for cookie authentication.

    Session cookies are SameSite=Lax, which already stops most cross-site POSTs. As a
    second layer, every state-changing request must carry an Origin (or Referer) that
    matches the frontend exactly.
    """

    def __init__(self, app: ASGIApp, *, allowed_origin: str) -> None:
        super().__init__(app)
        self._allowed_origin = allowed_origin.rstrip("/")

    async def dispatch(self, request: Request, call_next: CallNext) -> Response:
        if request.method in UNSAFE_METHODS and not self._is_trusted(request):
            return JSONResponse(status_code=403, content={"detail": "Origin not allowed."})
        return await call_next(request)

    def _is_trusted(self, request: Request) -> bool:
        origin = request.headers.get("origin")
        if origin is not None:
            return origin == self._allowed_origin
        referer = request.headers.get("referer")
        if referer is not None:
            return referer == self._allowed_origin or referer.startswith(self._allowed_origin + "/")
        return False


class ProxySecretMiddleware(BaseHTTPMiddleware):
    """Refuse API calls that did not come through the frontend proxy.

    Health endpoints stay open so the hosting platform can probe the service.
    """

    def __init__(self, app: ASGIApp, *, secret: str) -> None:
        super().__init__(app)
        self._secret = secret

    async def dispatch(self, request: Request, call_next: CallNext) -> Response:
        path = request.url.path
        is_guarded = path.startswith("/api/") and not path.startswith("/api/health")
        if is_guarded and not is_from_trusted_proxy(request, self._secret):
            return JSONResponse(status_code=403, content={"detail": "Forbidden."})
        return await call_next(request)
