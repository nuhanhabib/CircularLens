import type { NextConfig } from "next";

// Where the browser's /api/* calls are forwarded. Keeping the API behind the same
// origin as the UI lets the session cookie be first-party and SameSite=Lax.
// Rewrites are resolved at build time, so this must be set when running `next build`.
const apiOrigin = (process.env.API_INTERNAL_URL ?? "http://localhost:8000").replace(/\/$/, "");

const isProduction = process.env.NODE_ENV === "production";

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  ...(isProduction
    ? [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" }]
    : []),
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  output: "standalone",
  // Per-request CSP nonces (see src/proxy.ts) need fully dynamic rendering, so
  // prerendered shells are switched off.
  cacheComponents: false,
  partialPrefetching: false,
  agentRules: false,
  experimental: {
    agentUpgrade: false,
    // The proxy buffers request bodies up to this size and silently truncates the
    // rest, so it must exceed the API's upload limit (MAX_UPLOAD_MB, default 10).
    proxyClientMaxBodySize: "11mb",
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
