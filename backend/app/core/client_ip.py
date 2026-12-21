import hmac
import ipaddress

from fastapi import Request

CLIENT_IP_HEADER = "x-client-ip"
PROXY_SECRET_HEADER = "x-proxy-secret"  # noqa: S105 (a header name, not a secret)


def is_from_trusted_proxy(request: Request, proxy_secret: str | None) -> bool:
    """True when the request came through our frontend proxy (it knows the shared secret)."""
    if not proxy_secret:
        return False
    supplied = request.headers.get(PROXY_SECRET_HEADER, "")
    return hmac.compare_digest(supplied.encode(), proxy_secret.encode())


def client_ip(request: Request, proxy_secret: str | None) -> str:
    """Return the caller's address for rate limiting.

    X-Forwarded-For is not used: some hosts (Render) append to whatever the caller
    sent, so its contents can be forged. Instead the frontend proxy, which sits behind
    an edge that does set the client address reliably (Vercel), passes it in
    X-Client-IP, and that header is honoured only alongside the shared proxy secret.
    """
    peer = request.client.host if request.client else "unknown"
    if not is_from_trusted_proxy(request, proxy_secret):
        return peer

    candidate = request.headers.get(CLIENT_IP_HEADER, "").strip()
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return peer
