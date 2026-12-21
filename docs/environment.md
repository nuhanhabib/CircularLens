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
| `MAX_UPLOAD_MB` | no | `10` | Largest accepted PDF (1 to 20). Above 10, raise `proxyClientMaxBodySize` in `frontend/next.config.ts` to match; on Vercel anything above 4.5 MB also needs `VERCEL_SUPPORT_LARGE_REQUEST_BODY=1`. |
| `MAX_PAGES` | no | `500` | Largest accepted page count. |
| `MAX_DOCUMENTS_PER_USER` | no | `200` | Documents a user may keep. |
| `UPLOAD_MAX_ATTEMPTS` / `UPLOAD_WINDOW_SECONDS` | no | `30` / `3600` | Uploads allowed per user within the window. |
| `PARSE_TIMEOUT_SECONDS` | no | `90` | Wall-clock limit for reading one PDF. The parser runs in a child process that is killed at this limit. |
| `PARSE_MEMORY_MB` | no | `768` | Memory limit of the parser process. |
| `LLM_PROVIDER` | no | `gemini` if `GEMINI_API_KEY` is set, else `fake` | `gemini` or `fake`, for both embeddings and answers. `fake` is a deterministic offline stand-in for tests and local work: hashed word vectors and extractive answers, with no real language understanding. Production requires `gemini`. |
| `GEMINI_API_KEY` | production | | Google Gemini API key, from https://aistudio.google.com/apikey. Needed by the API (answers, question embeddings) and the worker (document embeddings). |
| `GEMINI_EMBEDDING_MODEL` | no | `gemini-embedding-001` | Embedding model. Vectors are stored at 768 dimensions; switching models means re-processing documents. |
| `GEMINI_ANSWER_MODEL` | no | `gemini-3.1-flash-lite` | Model that writes answers. It must support structured JSON output. |
| `GEMINI_TIMEOUT_SECONDS` | no | `60` | Timeout for one answer request. |
| `EMBEDDING_PRICE_PER_MTOK` | no | `0.15` | USD per million embedding tokens, for cost estimates. |
| `ANSWER_INPUT_PRICE_PER_MTOK` / `ANSWER_OUTPUT_PRICE_PER_MTOK` | no | `0.25` / `1.50` | USD per million input and output tokens of the answer model. Update them when changing `GEMINI_ANSWER_MODEL`. |
| `DAILY_TOKEN_LIMIT` | no | `200000` | Tokens (answer input and output plus embeddings, including document uploads) a user may use per day before questions are refused. |
| `USAGE_TIMEZONE` | no | `Asia/Dhaka` | Time zone whose midnight starts a new usage day. |
| `QUESTION_MAX_ATTEMPTS` / `QUESTION_WINDOW_SECONDS` | no | `20` / `60` | Questions allowed per user within the window. |
| `MAX_QUESTION_CHARS` | no | `1000` | Longest accepted question. |
| `RETRIEVAL_CANDIDATES` | no | `30` | Passages taken from each of the vector and full-text searches before merging. |
| `ANSWER_PASSAGES` | no | `8` | Passages sent to the answer model after re-ranking. |
| `EMBEDDING_BATCH_SIZE` | no | `50` | Chunks per embedding request (1 to 100). |
| `WORKER_IN_PROCESS` | no | `false` | Run the ingestion worker inside the API process. Use on hosts without free background workers (Render's free tier). Otherwise run `python -m app.worker` as its own service. |
| `WORKER_SWEEP_SECONDS` | no | `900` | How often an idle worker checks the queue without a wake-up signal. Longer values let a serverless database (Neon) suspend when idle. |
| `WORKER_MAX_ATTEMPTS` | no | `3` | Attempts before a document that keeps crashing its worker is marked failed. |
| `LOG_LEVEL` | no | `INFO` | Python log level. |
| `PORT` | no | `8000` | Listening port inside the container (Render and Railway inject this). |

Production refuses to start unless `COOKIE_SECURE=true`, `FRONTEND_ORIGIN` uses https,
`PROXY_SHARED_SECRET` is at least 32 characters long and Gemini embeddings are
configured.

The worker (`python -m app.worker`) reads the same variables as the API; it needs
`DATABASE_URL`, `REDIS_URL` and `GEMINI_API_KEY`.

## Web app (`frontend/`)

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `API_INTERNAL_URL` | yes, at build time | `http://localhost:8000` | Base URL of the API. Browser calls to `/api/*` are forwarded here. Rewrites are fixed when `next build` runs, so set this in the build environment (Vercel: Project Settings > Environment Variables). |
| `PROXY_SHARED_SECRET` | production | | Same value as the API's. Added to forwarded API calls by `src/proxy.ts`; never sent to the browser. |
| `VERCEL_SUPPORT_LARGE_REQUEST_BODY` | on Vercel, for uploads over 4.5 MB | | Set to `1` to raise Vercel's request body limit from 4.5 MB to 20 MiB. The proxy only edits headers, so it is unaffected by the body becoming unavailable to it. |
| `VERCEL` | set by Vercel | | When `1`, the client address from Vercel's edge is passed to the API for per-address rate limiting. Vercel overwrites `X-Forwarded-For`, so the value cannot be forged; elsewhere it is not trusted. |

## Docker Compose (`.env` in the repository root)

| Variable | Description |
| --- | --- |
| `POSTGRES_PASSWORD` | Password of the local container's superuser. Used once, by `db/init/01-roles.sh`, to create the two roles below. |
| `DB_OWNER_PASSWORD` | Password for `circularlens_owner`, which owns the schema and runs migrations. |
| `DB_APP_PASSWORD` | Password for `circularlens_app`, which the API uses: row reads and writes only, no schema changes. |
| `PROXY_SHARED_SECRET` | Passed to both the API and the web container. |
| `GEMINI_API_KEY` | Passed to the API and worker. Leave empty locally to use fake embeddings. |

## Tests

| Variable | Default | Description |
| --- | --- | --- |
| `TEST_DATABASE_URL` | `postgresql://postgres:postgres@127.0.0.1:5432/circularlens_test` | The test suite creates this database if missing and migrates it from scratch. Needs the pgvector extension available. |
| `TEST_REDIS_URL` | `redis://127.0.0.1:6379/15` | Flushed after every test; use a dedicated database number. |
| `E2E_BASE_URL` | `http://localhost:3000` | Where Playwright points. |
| `PLAYWRIGHT_CHROMIUM_PATH` | | Optional path to a locally installed Chrome or Chromium. |
| `RUN_LIVE_TESTS` | | Set to `1`, with `GEMINI_API_KEY`, to run the test that sends a prompt-injection document to the real Gemini API. |
