# Security audit

Audit of CircularLens against the project's security requirements, done at the end of
Phase 4 (December 2026). Each item lists what was checked and how; "test" names refer
to the automated suites, which run in CI on every pull request and push to `main`.

**Result: all ten required items pass.** Residual risks and items that still need
checking in a real deployment are listed at the end.

## Required items

### 1. Credentials only in environment variables; history scanned for secrets

**Pass.**

- All configuration is read from the environment by `backend/app/core/config.py`
  (pydantic-settings); secrets are `SecretStr`, so they are not printed in logs or
  error messages. The web app reads `PROXY_SHARED_SECRET` only in server-side code.
- `git ls-files` lists exactly two environment files, `.env.example` and
  `frontend/.env.example`, both with placeholders. `.env` and `.env.*` are ignored.
- CI runs gitleaks over every commit on every branch (`--log-opts=--all`); it passed
  on `main`. A manual pattern search of the full history for cloud keys, private keys
  and tokens found nothing.

### 2. Debug off in production; no stack traces to clients

**Pass.**

- FastAPI is created with `debug=False` in every environment. In production the
  interactive docs and OpenAPI schema are not registered at all (checked by listing
  the routes of a production-configured app; test
  `test_api_docs_are_disabled_in_production`).
- Unexpected errors are caught by the outermost middleware and answered with a
  generic message and a request id; the traceback goes to the server log only (test
  `test_unexpected_errors_return_no_stack_trace`).
- Validation errors are rewritten so they never echo submitted values, which
  FastAPI does by default and which would leak passwords (test
  `test_short_password_is_rejected_without_echoing_input`).
- The web app's error page shows a generic message.

### 3. Admin features protected on the server

**Pass.**

- `/api/admin/users` and `/api/admin/usage` depend on `require_admin`, which checks
  the role stored in the database. An inventory of every route confirms these are the
  only admin routes and that every other non-public route requires a signed-in user.
  Public routes: health checks, register, login, logout.
- Tests: `test_admin_routes_require_authentication`,
  `test_admin_routes_reject_regular_users`, `test_usage_overview_is_admin_only`, and
  the browser test "regular users cannot use the admin area".
- Admins see usage totals but not content: row-level security grants admin requests
  read access to `usage_daily` only (test `test_admin_scope_reveals_usage_but_no_content`).

### 4. Users can only access their own data, with tests

**Pass.**

- Every query on user content filters by the owner explicitly. In addition, Postgres
  row-level security (forced, so it applies to the table owner too) hides other
  users' rows in `documents`, `document_files`, `document_pages`, `chunks`,
  `conversations`, `messages` and `usage_daily`. Each transaction is scoped to the
  signed-in user; scopes are transaction-local and do not leak between pooled
  connections (test `test_scope_does_not_leak_into_the_next_transaction`).
- The test suite runs the application as a non-superuser role, because superusers
  bypass row-level security. Tests prove isolation through the API (other users get
  404 for documents, pages, conversations, retries and deletes; their searches and
  questions cannot reach another user's chunks) and directly at the database
  (unfiltered queries return nothing; inserts, updates and deletes against another
  user's rows fail or affect no rows; the app role cannot disable row-level security).
  See `tests/test_document_isolation.py`, `tests/test_chat_api.py`,
  `tests/test_retrieval.py` and `tests/test_admin_usage.py`.

### 5. Input validated with Pydantic; no raw HTML rendering

**Pass.**

- Every request body is a Pydantic model; models that accept user input reject
  unknown fields. Path and query parameters are typed (UUIDs, bounded integers).
  Uploads are checked by content (`%PDF-` header), size (enforced while the body
  streams in) and page count; filenames are reduced to a display name and never used
  as paths.
- The web app renders answers, quotes, page text, filenames and error messages as
  React text. A search of the source finds no `dangerouslySetInnerHTML` or
  `innerHTML`. Tests render hostile markup from the server and from a model answer and
  confirm no element is created (`AuthForm.test.tsx`, `ChatWorkspace.test.tsx`).
- The answer pipeline returns only verified, plain-text answers (see "Prompt
  injection" below).

### 6. Rate limiting on login, upload and question endpoints

**Pass.**

- Redis fixed-window limits: login per client address and per email, registration per
  client address, uploads and questions per user, plus a daily token limit per user.
  If Redis is unavailable these endpoints refuse requests rather than run unprotected.
- Client addresses are taken only from the frontend proxy, authenticated by a shared
  secret, because Render appends caller-supplied `X-Forwarded-For` values.
- Tests: `tests/test_rate_limit.py`, `test_uploads_are_rate_limited`,
  `test_questions_are_rate_limited`, `test_daily_token_limit_blocks_further_questions`,
  `test_limiter_fails_closed_when_redis_is_down`.

### 7. Strict CORS and security headers

**Pass.**

- CORS allows only `FRONTEND_ORIGIN`, with credentials; a preflight from another
  origin gets no allow header (test `test_cors_allows_only_the_frontend_origin`, and
  checked against the running stack). State-changing requests must also carry a
  matching `Origin` or `Referer`.
- Checked on a production build: pages send a per-request nonce
  `Content-Security-Policy` with `strict-dynamic`, `frame-ancestors 'none'`,
  `object-src 'none'` and `connect-src 'self'`, plus `Strict-Transport-Security`,
  `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy` and `Permissions-Policy`. API responses send a deny-all CSP,
  `nosniff`, `DENY`, `no-referrer` and `Cache-Control: no-store`. HSTS on the API is
  enabled in production.

### 8. Least-privilege database user; no public database port

**Pass.**

- The API and worker connect as `circularlens_app`, which can read and write rows but
  owns nothing: it cannot create, alter or drop tables or disable row-level security
  (checked by hand in Phase 1; test `test_app_role_cannot_switch_off_row_level_security`).
  Migrations run as a separate owner role. Setup scripts: `db/init/01-roles.sh`
  (Docker) and `db/neon-roles.sql` (Neon).
- Docker Compose publishes only the web app, on 127.0.0.1. Postgres, Redis and the
  API are on an internal network.

### 9. No exposure of uploaded files, .git, .env, logs or backups

**Pass.**

- The API has no static file routes; uploaded PDFs are stored in Postgres and never
  sent back (citations show extracted page text instead). Test
  `test_uploaded_files_are_never_served_back`.
- Probed on a running production build of the web app: `/.env`, `/.env.local`,
  `/.git/config`, `/.git/HEAD`, `/package.json`, `/next.config.ts`, `/server.js`,
  `/Dockerfile`, `/uploads/...`, `/backups/...`, `/logs/...` and path-traversal
  variants through `/api` and `/_next/static` all return 404. Direct requests to the
  API without the proxy secret get 403.
- Container images are built with `.dockerignore` files that exclude `.env`, tests and
  local data; the web image contains only Next.js's standalone output.

### 10. Unused packages removed; dependencies pinned; audits clean

**Pass.**

- Every direct dependency is pinned to an exact version in `backend/pyproject.toml`
  and `frontend/package.json`, with lock files (`uv.lock`, `package-lock.json`)
  recording hashes.
- Unused-package review: `@vitest/coverage-v8` was unused and has been removed.
  `bijoy-unicode` was added in this round for legacy Bangla fonts and reviewed first
  (see residual risks). Python packages with no direct import are used indirectly and kept: uvicorn (the
  server), psycopg (the SQLAlchemy driver), email-validator (Pydantic `EmailStr`),
  python-multipart (uploads) and tzdata (time zones in slim images). The npm tool's
  report of Tailwind packages as unused is a false positive (they are loaded from CSS
  and config files).
- `pip-audit --strict`: no known vulnerabilities. `npm audit`: 0 vulnerabilities. Both
  run in CI and fail the build on findings.

## Additional measures

- **Prompt injection.** Document text is sent only inside marked data blocks whose
  closing marker carries a random per-request token; rules live in the system
  instruction; earlier answers are never fed back. Every citation must quote its
  passage verbatim and answers without a valid citation are reported as not found.
  Tested with a malicious PDF and a simulated compromised model
  (`tests/test_prompt_injection.py`).
- **Untrusted PDFs** are parsed in a separate process with time, memory and CPU limits
  (tested with a parser that hangs and one that exhausts memory). Legacy Bangla
  conversion, done by the third-party `bijoy-unicode` package, runs in that same
  process, so its handling of untrusted text is under the same limits.
- **Sessions** are random 256-bit tokens stored only as hashes, in `HttpOnly`,
  `Secure`, `SameSite=Lax` cookies; logout revokes them on the server. Passwords use
  Argon2id; failed logins do not reveal whether an account exists.

## Residual risks and follow-ups

- **Not yet exercised against real services.** The Docker images have not been built
  (the audit environment had no Docker daemon); the Gemini integration has only run
  against offline stand-ins, and the live prompt-injection test
  (`RUN_LIVE_TESTS=1`) is pending. Run both before going live.
- **Managed services are internet-facing by design.** Neon and Upstash endpoints are
  protected by credentials and TLS rather than network isolation. Use strong generated
  passwords, and Neon's IP allow list where the plan offers it.
- **Account features not built:** password reset, email verification, multi-factor
  authentication and self-service account deletion.
- **No malware scanning of uploads.** Files are never executed or served, which limits
  the risk; a scanner such as ClamAV could be added in the worker.
- **A young dependency.** `bijoy-unicode` (added for legacy Bangla fonts) is new and has
  a single maintainer. It was reviewed before adoption (MIT licence; imports only `re`,
  `math` and `base64`, the last to decode a built-in data table; no file, network or
  process access), is pinned to an exact version with its hash in `uv.lock`, and runs
  sandboxed. Review its source again before any upgrade.
- **Fixed-window rate limits** allow a burst at window boundaries; acceptable at this
  scale.
- **The `server: uvicorn` header** appears only when uvicorn is started by hand; the
  production image runs it with `--no-server-header`.
