from fastapi import Request


def client_ip(request: Request, trusted_proxy_hops: int) -> str:
    """Return the caller's address for rate limiting.

    Each trusted proxy appends the address it received the request from to
    X-Forwarded-For, so with N trusted proxies the real client is the Nth entry from
    the right. Entries further left are supplied by the client and can be forged, so
    they are never used.
    """
    peer = request.client.host if request.client else "unknown"
    if trusted_proxy_hops == 0:
        return peer

    forwarded = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",")]
    forwarded = [p for p in forwarded if p]
    if len(forwarded) < trusted_proxy_hops:
        return peer
    return forwarded[-trusted_proxy_hops]
