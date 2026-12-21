# CircularLens

Ask questions about your own PDF documents (Bangladesh Bank circulars, NBR tax notices,
company policies) in English or Bangla, and get answers that cite the exact page and
passage they came from.

> Status: Phases 1 and 2 of 4 are complete: authentication, CI, and the ingestion
> pipeline (upload, parsing, chunking, embedding, status tracking). Retrieval,
> answering and evaluation follow; sections marked *Planned* describe that work.

## The problem

Regulatory documents are long, frequently amended and often bilingual. Finding which
circular changed a limit, or what a notice actually requires, means reading dozens of
PDFs. General chat tools answer confidently without showing their source. CircularLens
answers only from the documents you upload, shows the page and passage behind every
claim, and says plainly when the answer is not in your documents.

## Architecture

```mermaid
flowchart LR
    Browser["Browser"]

    subgraph Web["Web app (Next.js, Vercel)"]
        Pages["Pages<br/>nonce-based CSP"]
        Proxy["/api proxy<br/>adds shared secret"]
    end

    subgraph API["API (FastAPI, Render)"]
        Auth["Auth and sessions"]
        Ingest["Ingestion endpoints"]
        QA["Question answering"]
    end

    Worker["Ingestion worker"]
    PG[("PostgreSQL + pgvector<br/>(Neon)")]
    Redis[("Redis<br/>(Upstash)")]
    Gemini["Google Gemini API<br/>embeddings and answers"]

    Browser -->|HTTPS| Pages
    Browser -->|"/api/* same origin"| Proxy
    Proxy -->|"X-Proxy-Secret"| API
    Auth --> PG
    Auth -->|rate limits| Redis
    Ingest -->|"queued rows"| PG
    Ingest -->|"wake-up signal"| Redis
    Redis --> Worker
    Worker -->|"claim job, store chunks"| PG
    Worker --> Gemini
    QA --> PG
    QA --> Gemini
```

The browser only ever talks to the web app's origin. Calls to `/api/*` are forwarded by
Next.js to the API, so the session cookie is first-party and can be `SameSite=Lax`, and
the API never needs to accept cross-site requests.

## How ingestion works

1. **Upload.** The API accepts a PDF of up to 10 MB, checks its content (the `%PDF-`
   header, not the name or declared type), rejects duplicates, and stores the bytes in
   Postgres with status `queued`. The bytes are only ever parsed: no route serves them.
2. **Queue.** The `documents` table is the job queue. Workers claim the oldest queued
   row with `FOR UPDATE SKIP LOCKED`, so two workers never take the same document and a
   job survives any restart. Redis carries only a wake-up signal; if that is lost, the
   worker's periodic sweep still finds the job. A document whose worker died is claimed
   again after a grace period, and marked failed after three attempts.
3. **Parsing in a sandbox.** pypdf extracts text page by page in a separate child
   process with a 90-second timeout and memory and CPU limits, so a malicious or broken
   file can only take down that child. Password-protected, empty and oversized files
   fail with a message the user can act on.
4. **Cleaning.** Unicode is normalized (NFC, which matters for Bangla), invisible
   characters are removed while the joiners Bangla needs are kept, words hyphenated
   across lines are rejoined, and running headers, footers and page numbers (English or
   Bangla) are dropped.
5. **Chunking.** Each page is split into chunks of about 1,000 characters on sentence
   boundaries (including the Bangla daari, "।"), with about 200 characters of overlap.
   Chunks never cross a page, so every chunk has exactly one page number to cite.
6. **Embedding and indexing.** Chunks are embedded with Gemini (`gemini-embedding-001`,
   768 dimensions, `RETRIEVAL_DOCUMENT` task type) and stored in pgvector with an HNSW
   index. Postgres also keeps a full-text search vector for each chunk (GIN index) and
   the cleaned text of every page, for showing a citation in context.

The library page shows each document's status (queued, processing, ready or failed,
with the reason) and refreshes on its own while work is in progress.

## How retrieval and citations work (Planned, Phase 3)

1. **Hybrid retrieval.** A question is matched two ways, by vector similarity and by
   PostgreSQL full-text search, and the two ranked lists are merged and re-ranked.
2. **Grounded answering.** Gemini receives only the top passages, marked as untrusted
   data, and must return JSON: the answer plus citations (document, page, quoted passage).
   The server validates that JSON and checks that each quote appears in the cited
   passage before anything reaches the user.

## Evaluation (Planned, Phase 4)

A script runs 30+ questions with known source pages over public sample documents and
reports retrieval hit rate, citation accuracy and "not found" correctness.

| Metric | Result |
| --- | --- |
| Retrieval hit rate | not yet measured |
| Citation accuracy | not yet measured |
| "Not found" correctness | not yet measured |

## Repository layout

```
backend/        FastAPI app, SQLAlchemy models, Alembic migrations, pytest suite
frontend/       Next.js App Router app, Vitest unit tests, Playwright end-to-end tests
db/             Database role setup (local init script and a Neon SQL script)
docs/           Environment variable reference
.github/        CI workflow
```

## Running locally

### With Docker Compose

```bash
cp .env.example .env        # then replace every change-me value
docker compose up --build
```

Open http://localhost:3000. Compose starts Postgres (with pgvector), Redis, a one-off
migration job, the API, the ingestion worker and the web app. Only the web app is
published, and only on 127.0.0.1. Without `GEMINI_API_KEY` in `.env`, documents are
indexed with offline fake embeddings, which is enough to try the flow but not for useful
search.

To create an admin account:

```bash
docker compose exec api python -m app.cli create-admin --email you@example.com
```

The password is asked for interactively, so it never appears in shell history.

### Without Docker

Requires Python 3.12, [uv](https://docs.astral.sh/uv/), Node 22, PostgreSQL 16 with
pgvector, and Redis.

```bash
# API
cd backend
uv sync
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/circularlens
export COOKIE_SECURE=false
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
uv run python -m app.worker              # in another terminal (or set WORKER_IN_PROCESS=true)

# Web app (second terminal)
cd frontend
npm ci
npm run dev
```

Every variable is documented in [docs/environment.md](docs/environment.md).

## Tests

```bash
cd backend && uv run pytest              # API: needs Postgres and Redis running
cd frontend && npm test                  # unit tests
cd frontend && npm run test:e2e          # end-to-end, against a running stack
```

CI (`.github/workflows/ci.yml`) runs on every push and pull request: secret scanning
of the full git history with gitleaks; ruff, mypy, pytest, a migration drift check and
pip-audit for the API; Prettier, ESLint, TypeScript, Vitest, a production build and
npm audit for the web app; and the Playwright suite against a live API and web app.

## Security measures

Implemented so far:

- **Passwords** are hashed with Argon2id. Login takes the same time for unknown accounts
  and returns the same message, so it cannot be used to discover registered emails.
- **Sessions** are random 256-bit tokens in an `HttpOnly`, `Secure`, `SameSite=Lax`
  cookie. Only a SHA-256 hash is stored, so a database leak does not expose live
  sessions. Logout deletes the session on the server.
- **CSRF.** Besides `SameSite=Lax`, every state-changing request must carry an `Origin`
  (or `Referer`) that matches the frontend exactly.
- **Rate limiting** in Redis: login per client address and per email; registration per
  client address; uploads per user. If Redis is down these endpoints refuse requests (fail closed).
- **Client addresses** come only from the frontend proxy, authenticated by a shared
  secret, because some hosts let callers forge `X-Forwarded-For`.
- **The API is not publicly usable on its own.** In production every `/api` request
  except health checks must come through the frontend proxy.
- **Per-user data isolation in the database.** Documents, files, page text and chunks
  carry their owner's id and are protected by Postgres row-level security: every
  transaction is scoped to the signed-in user, so even a query that forgot its
  `WHERE user_id = ...` cannot return or change another user's rows. Application queries
  filter by user as well. The test suite runs as a non-superuser role (superusers skip
  these policies) and proves both layers: other users get 404s through the API, and
  unfiltered queries see nothing at the database.
- **Untrusted uploads.** Files are identified by content, limited in size (an oversized body is cut off as it streams in, rather than
  being received in full first) and page count, parsed
  in a resource-limited child process, never executed, and never served back by any
  route. Stored filenames are reduced to a display name and never used as paths.
- **Admin routes** are checked on the server (`require_admin`); the UI only hides links.
- **Input validation** with Pydantic on every request body; unknown fields are rejected.
  Validation errors never echo submitted values (FastAPI's default does, which would
  leak passwords).
- **No stack traces to clients.** Unexpected errors return a generic message and a
  request id; details go to the server log. Interactive API docs are off in production.
- **Headers.** The web app sends a per-request nonce Content-Security-Policy with
  `strict-dynamic`, plus HSTS, `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy` and `Permissions-Policy`. The API sends a deny-all CSP and the same
  set. CORS allows only the frontend origin.
- **No raw HTML.** React escapes all text; nothing uses `dangerouslySetInnerHTML`. A
  test confirms that a hostile server message renders as text.
- **Least-privilege database access.** The API connects as a role that can read and
  write rows but cannot create, alter or drop tables; migrations use a separate owner
  role. The database port is never published.
- **No sensitive files are served.** The API has no static file routes; the web image
  contains only the built app. Secrets live in environment variables; only
  `.env.example` files are committed.
- **Dependencies** are pinned to exact versions with lock files and audited in CI.

A full audit against the project's security checklist will be reported at the end of
the final phase.

## Deployment (free tiers)

| Component | Service | Notes |
| --- | --- | --- |
| Web app | Vercel | Root directory `frontend`. Set `API_INTERNAL_URL`, `PROXY_SHARED_SECRET` and, for uploads over 4.5 MB, `VERCEL_SUPPORT_LARGE_REQUEST_BODY=1`. |
| API | Render (or Railway) | Docker service from `backend/Dockerfile`. Pre-deploy command `alembic upgrade head` with `MIGRATION_DATABASE_URL` set. Health check path `/api/health`. Render's free tier has no background workers, so set `WORKER_IN_PROCESS=true`. |
| Database | Neon | Enable pgvector by running `db/neon-roles.sql` as the owner after creating the `circularlens_app` role. |
| Redis | Upstash | Use the `rediss://` URL. |

## Limitations and next steps

- Phase 3: hybrid retrieval, grounded JSON answers with server-side validation,
  prompt-injection tests, usage and cost tracking, and the chat interface with clickable
  citations.
- Phase 4: evaluation harness and report, admin usage overview, final security audit.
- **Scanned PDFs** without a text layer are rejected with a clear message; OCR is not
  supported yet.
- **Legacy Bangla fonts.** Older Bangla documents typed in Bijoy-era fonts (for example
  SutonnyMJ) store Latin letters that only look like Bangla through the font. Text
  extracted from them is not real Bangla and will not match Bangla questions. Converting
  that encoding is a possible later addition.
- **Free-tier hosting.** Hosts sleep when idle, so the first request after a pause is
  slow, and an in-process worker sleeps with the API. Uploads above 4.5 MB on Vercel
  need the opt-in described above.
- Uploaded files are stored in Postgres. That suits free tiers (no shared disk between
  services) but would move to object storage at larger scale.
