# CircularLens

Ask questions about your own PDF documents (Bangladesh Bank circulars, NBR tax notices,
company policies) in English or Bangla, and get answers that cite the exact page and
passage they came from.

> Status: Phase 1 of 4 is complete: repository, local stack, API and web skeletons,
> database migrations, authentication and CI. Ingestion, retrieval, answering and
> evaluation follow in later phases; sections below marked *Planned* describe that work.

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

    Worker["Ingestion worker<br/>(Phase 2)"]
    PG[("PostgreSQL + pgvector<br/>(Neon)")]
    Redis[("Redis<br/>(Upstash)")]
    Gemini["Google Gemini API<br/>embeddings and answers"]

    Browser -->|HTTPS| Pages
    Browser -->|"/api/* same origin"| Proxy
    Proxy -->|"X-Proxy-Secret"| API
    Auth --> PG
    Auth -->|rate limits| Redis
    Ingest -->|jobs| Redis
    Redis --> Worker
    Worker --> PG
    Worker --> Gemini
    QA --> PG
    QA --> Gemini
```

The browser only ever talks to the web app's origin. Calls to `/api/*` are forwarded by
Next.js to the API, so the session cookie is first-party and can be `SameSite=Lax`, and
the API never needs to accept cross-site requests.

## How retrieval and citations work (Planned, Phases 2 and 3)

1. **Ingestion.** Each uploaded PDF is checked (type, size, page count), stored outside
   any public path, and processed by a background worker: text is extracted page by page,
   cleaned, and split into overlapping chunks that keep their page numbers. Each chunk is
   embedded with Gemini and stored in pgvector alongside a full-text search vector.
2. **Hybrid retrieval.** A question is matched two ways, by vector similarity and by
   PostgreSQL full-text search, and the two ranked lists are merged and re-ranked.
3. **Grounded answering.** Gemini receives only the top passages, marked as untrusted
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
migration job, the API and the web app. Only the web app is published, and only on
127.0.0.1.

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

Implemented in Phase 1:

- **Passwords** are hashed with Argon2id. Login takes the same time for unknown accounts
  and returns the same message, so it cannot be used to discover registered emails.
- **Sessions** are random 256-bit tokens in an `HttpOnly`, `Secure`, `SameSite=Lax`
  cookie. Only a SHA-256 hash is stored, so a database leak does not expose live
  sessions. Logout deletes the session on the server.
- **CSRF.** Besides `SameSite=Lax`, every state-changing request must carry an `Origin`
  (or `Referer`) that matches the frontend exactly.
- **Rate limiting** in Redis: login per client address and per email; registration per
  client address. If Redis is down these endpoints refuse requests (fail closed).
- **Client addresses** come only from the frontend proxy, authenticated by a shared
  secret, because some hosts let callers forge `X-Forwarded-For`.
- **The API is not publicly usable on its own.** In production every `/api` request
  except health checks must come through the frontend proxy.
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
| Web app | Vercel | Root directory `frontend`. Set `API_INTERNAL_URL` and `PROXY_SHARED_SECRET`. |
| API | Render (or Railway) | Docker service from `backend/Dockerfile`. Pre-deploy command `alembic upgrade head` with `MIGRATION_DATABASE_URL` set. Health check path `/api/health`. |
| Database | Neon | Enable pgvector by running `db/neon-roles.sql` as the owner after creating the `circularlens_app` role. |
| Redis | Upstash | Use the `rediss://` URL. |

## Limitations and next steps

- Phase 2: PDF upload with validation, background ingestion worker, chunking,
  embeddings, ingestion status, and per-user isolation tests for documents and chunks.
- Phase 3: hybrid retrieval, grounded JSON answers with server-side validation,
  prompt-injection tests, usage and cost tracking, and the chat interface with clickable
  citations.
- Phase 4: evaluation harness and report, admin usage overview, final security audit.
- Free-tier hosts sleep when idle, so the first request after a pause can be slow.
- Scanned PDFs without a text layer are out of scope until OCR is added.
