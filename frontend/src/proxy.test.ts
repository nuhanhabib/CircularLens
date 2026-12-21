// @vitest-environment node
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { buildContentSecurityPolicy, proxy, SESSION_COOKIE } from "@/proxy";

afterEach(() => vi.unstubAllEnvs());

// NextResponse.next() exposes rewritten request headers with this prefix.
const forwarded = (response: Response, name: string) =>
  response.headers.get(`x-middleware-request-${name}`);

describe("buildContentSecurityPolicy", () => {
  it("is strict in production", () => {
    const csp = buildContentSecurityPolicy("abc", false);
    expect(csp).toContain("script-src 'self' 'nonce-abc' 'strict-dynamic'");
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("object-src 'none'");
    expect(csp).not.toContain("unsafe-eval");
    expect(csp).not.toContain("unsafe-inline");
  });
});

describe("proxy", () => {
  it("redirects signed-out visitors away from protected pages", () => {
    const response = proxy(new NextRequest("http://localhost:3000/documents?x=1"));
    expect(response.status).toBe(307);
    const location = new URL(response.headers.get("location")!);
    expect(location.pathname).toBe("/login");
    expect(location.searchParams.get("next")).toBe("/documents?x=1");
  });

  it("lets requests with a session cookie through and sets a nonce CSP", () => {
    const request = new NextRequest("http://localhost:3000/documents", {
      headers: { cookie: `${SESSION_COOKIE}=token` },
    });
    const response = proxy(request);
    expect(response.headers.get("location")).toBeNull();
    expect(response.headers.get("content-security-policy")).toMatch(/'nonce-[A-Za-z0-9+/=]+'/);
  });

  it("does not guard public pages", () => {
    const response = proxy(new NextRequest("http://localhost:3000/login"));
    expect(response.headers.get("location")).toBeNull();
  });
});

describe("API forwarding", () => {
  const apiRequest = (headers: Record<string, string>) =>
    new NextRequest("http://localhost:3000/api/auth/me", { headers });

  it("replaces caller-supplied trust headers with the proxy's own", () => {
    vi.stubEnv("PROXY_SHARED_SECRET", "server-side-secret");
    const response = proxy(
      apiRequest({
        "x-proxy-secret": "forged",
        "x-client-ip": "6.6.6.6",
        "x-forwarded-for": "6.6.6.6",
      }),
    );
    expect(forwarded(response, "x-proxy-secret")).toBe("server-side-secret");
    expect(forwarded(response, "x-client-ip")).toBeNull();
  });

  it("passes the client address only when running on Vercel", () => {
    vi.stubEnv("VERCEL", "1");
    const response = proxy(apiRequest({ "x-forwarded-for": "203.0.113.9" }));
    expect(forwarded(response, "x-client-ip")).toBe("203.0.113.9");
  });

  it("does not add a CSP to API responses", () => {
    expect(proxy(apiRequest({})).headers.get("content-security-policy")).toBeNull();
  });
});
