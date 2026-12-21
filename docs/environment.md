# Environment variables

Secrets live only in environment variables. The repository contains `.env.example`
files with placeholder values and nothing else; `.env` and `.env.*` are git-ignored.

## API (`backend/`)

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `ENVIRONMENT` | no | `development` | `development`, `test` or `production`. Production turns off the interactive API docs, turns on HSTS and refuses to start with unsafe settings (see below). |
| `DATABASE_URL` | yes | | Postgres URL for the **least-privilege app role** (`postgresql://user:pass@host:5432/db`). Neon URLs with `?sslmode=require` work unchanged. URL-encode special characters in the password. |
| `MIGRATION_DATABASE_URL` | no | `DATABASE_URL` | Postgres URL for the **owner role** used by `alembic upgrade head`. Set it wherever migrations run (Render pre-deploy command, CI). |
| `REDIS_URL` | no | `redis://localhost:6379/0` | Redis for rate limiting. Upstash provides a `rediss://` (TLS) URL. If Redis is unreachable, login and registration return 503 rather than running without brute-force protection. |
| `FRONTEND_ORIGIN` | no | `http://localhost:3000` | Exact origin of the web app, for example `https://circularlens.vercel.app`. Used for CORS and for the origin check on state-changing requests. Must be `https` in production. |
| `PROXY_SHARED_SECRET` | production | | Random string (32+ characters) shared with the web app. When set, the API refuses every `/api` request (except health checks) that does not carry it, so the API can only be used through the frontend. Generate with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. |
| `COOKIE_SECURE` | no | `true` | Marks the session cookie `Secure`. Must be `true` in production; `false` only for plain-http local setups other than `localhost`. |
| `SESSION_COOKIE_NAME` | no | `cl_session` | Name of the session cookie. The web app's route guard expects `cl_session`. |
| `SESSION_TTL_HOURS` | no | `168` | Session lifetime (1 to 720 hours). |
| `LOGIN_MAX_ATTEMPTS` / `LOGIN_WINDOW_SECONDS` | no | `10` / `900` | Login attempts allowed per client address and, separately, per email address within the window. |
| `REGISTER_MAX_ATTEMPTS` / `REGISTER_WINDOW_SECONDS` | no | `5` / `3600` | Registrations allowed per client address within the window. |
| `LOG_LEVEL` | no | `INFO` | Python log level. |
| `PORT` | no | `8000` | Listening port inside the container (Render and Railway inject this). |

Production refuses to start unless `COOKIE_SECURE=true`, `FRONTEND_ORIGIN` uses https
and `PROXY_SHARED_SECRET` is at least 32 characters long.

## Web app (`frontend/`)

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `API_INTERNAL_URL` | yes, at build time | `http://localhost:8000` | Base URL of the API. Browser calls to `/api/*` are forwarded here. Rewrites are fixed when `next build` runs, so set this in the build environment (Vercel: Project Settings > Environment Variables). |
| `PROXY_SHARED_SECRET` | production | | Same value as the API's. Added to forwarded API calls by `src/proxy.ts`; never sent to the browser. |
| `VERCEL` | set by Vercel | | When `1`, the client address from Vercel's edge is passed to the API for per-address rate limiting. Vercel overwrites `X-Forwarded-For`, so the value cannot be forged; elsewhere it is not trusted. |

## Docker Compose (`.env` in the repository root)

| Variable | Description |
| --- | --- |
| `POSTGRES_PASSWORD` | Password of the local container's superuser. Used once, by `db/init/01-roles.sh`, to create the two roles below. |
| `DB_OWNER_PASSWORD` | Password for `circularlens_owner`, which owns the schema and runs migrations. |
| `DB_APP_PASSWORD` | Password for `circularlens_app`, which the API uses: row reads and writes only, no schema changes. |
| `PROXY_SHARED_SECRET` | Passed to both the API and the web container. |
| `GEMINI_API_KEY` | Reserved for ingestion and answering (Phase 2 onwards). |

## Tests

| Variable | Default | Description |
| --- | --- | --- |
| `TEST_DATABASE_URL` | `postgresql://postgres:postgres@127.0.0.1:5432/circularlens_test` | The test suite creates this database if missing and migrates it from scratch. Needs the pgvector extension available. |
| `TEST_REDIS_URL` | `redis://127.0.0.1:6379/15` | Flushed after every test; use a dedicated database number. |
| `E2E_BASE_URL` | `http://localhost:3000` | Where Playwright points. |
| `PLAYWRIGHT_CHROMIUM_PATH` | | Optional path to a locally installed Chrome or Chromium. |
