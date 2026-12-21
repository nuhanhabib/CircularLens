import { NextResponse, type NextRequest } from "next/server";

export const SESSION_COOKIE = "cl_session";

const PROTECTED_PREFIXES = ["/chat", "/documents", "/admin"];

export function buildContentSecurityPolicy(nonce: string, isDev: boolean): string {
  return [
    "default-src 'self'",
    // 'strict-dynamic' lets scripts loaded by nonce-approved scripts run, nothing else.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDev ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' ${isDev ? "'unsafe-inline'" : `'nonce-${nonce}'`}`,
    "img-src 'self' blob: data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    ...(isDev ? [] : ["upgrade-insecure-requests"]),
  ].join("; ");
}

/**
 * The client address, but only where the hosting edge guarantees it. Vercel replaces
 * any caller-supplied X-Forwarded-For with the real address; a plain `next start`
 * passes the caller's value through, so it is not trusted there.
 */
function trustedClientIp(request: NextRequest): string | null {
  if (process.env.VERCEL !== "1") return null;
  const first = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  return first || null;
}

/** Calls to the API (rewritten to the backend in next.config.ts). */
export function forwardApiRequest(request: NextRequest): NextResponse {
  const headers = new Headers(request.headers);
  // Never pass on values a caller tried to set for these.
  headers.delete("x-client-ip");
  headers.delete("x-proxy-secret");

  const ip = trustedClientIp(request);
  if (ip) headers.set("x-client-ip", ip);
  const secret = process.env.PROXY_SHARED_SECRET;
  if (secret) headers.set("x-proxy-secret", secret);

  return NextResponse.next({ request: { headers } });
}

function renderPage(request: NextRequest): NextResponse {
  const { pathname, search } = request.nextUrl;

  // This only checks that a session cookie exists, to avoid flashing protected pages
  // to signed-out visitors. The API validates the session on every request.
  const isProtected = PROTECTED_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
  if (isProtected && !request.cookies.has(SESSION_COOKIE)) {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("next", `${pathname}${search}`);
    return NextResponse.redirect(loginUrl);
  }

  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const csp = buildContentSecurityPolicy(nonce, process.env.NODE_ENV === "development");

  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", csp);

  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export function proxy(request: NextRequest): NextResponse {
  if (request.nextUrl.pathname.startsWith("/api/")) {
    return forwardApiRequest(request);
  }
  return renderPage(request);
}

export const config = {
  matcher: [
    "/api/:path*",
    {
      // Pages only; static assets need no nonce.
      source: "/((?!api|_next/static|_next/image|favicon.ico).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
