# CircularLens

Ask questions about your own PDF documents (Bangladesh Bank circulars, NBR tax notices,
company policies) in English or Bangla, and get answers that cite the exact page and
passage they came from.

> Status: all four phases are complete: authentication, ingestion, hybrid retrieval,
> grounded answers with verified citations, usage limits, the chat interface, an
> evaluation harness over public documents, an admin usage overview, and a security
> audit ([docs/security-audit.md](docs/security-audit.md)).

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
    QA -->|"hybrid search"| PG
    QA -->|"grounded JSON answer"| Gemini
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
4. **Legacy Bangla fonts.** Many Bangla documents, including current Bangladesh Bank
   circulars, are typed in Bijoy-era fonts (SutonnyMJ and similar) that draw Bangla
   shapes over Latin letters, so their text extracts as "evsjv‡`k e¨vsK" instead of
   "বাংলাদেশ ব্যাংক". Each page is checked with `bijoy-unicode`'s detector and, only
   when it is confidently Bijoy, converted to Unicode; English words on such pages are
   kept, and English pages are never touched (checked on all 186 pages of the
   English evaluation documents). The conversion runs inside the same sandboxed process.
5. **Cleaning.** Unicode is normalized (NFC, which matters for Bangla), invisible
   characters are removed while the joiners Bangla needs are kept, words hyphenated
   across lines are rejoined, and running headers, footers and page numbers (English or
   Bangla) are dropped.
6. **Chunking.** Each page is split into chunks of about 1,000 characters on sentence
   boundaries (including the Bangla daari, "।"), with about 200 characters of overlap.
   Chunks never cross a page, so every chunk has exactly one page number to cite.
7. **Embedding and indexing.** Chunks are embedded with Gemini (`gemini-embedding-001`,
   768 dimensions, `RETRIEVAL_DOCUMENT` task type) and stored in pgvector with an HNSW
   index. Postgres also keeps a full-text search vector for each chunk (GIN index) and
   the cleaned text of every page, for showing a citation in context.

The library page shows each document's status (queued, processing, ready or failed,
with the reason) and refreshes on its own while work is in progress.

## How retrieval and citations work

1. **Hybrid search.** The question is embedded (`RETRIEVAL_QUERY` task type) and
   matched two ways over the user's ready documents: by vector similarity in pgvector,
   which finds passages that mean the same thing even in different words or across
   English and Bangla, and by Postgres full-text search, which finds exact terms such as
   circular numbers and defined terms that embeddings blur. For a follow-up question the
   previous question joins the search, so "and for students?" still finds the right
   circular.
2. **Merge and re-rank.** The two ranked lists are merged with reciprocal rank fusion
   (a passage scores `1/(60 + rank)` in each list), which needs no tuning between the
   two scoring scales. Passages containing the question's numbers ("Circular No. 12",
   "2024") are then moved up. The top eight go to the model. If nothing matches, the
   model is not called at all.
3. **Grounded answer.** Gemini receives the passages, labelled `P1`, `P2`, ..., and a
   system instruction to answer only from them, cite each statement as `[P2]`, copy the
   supporting words exactly into a quote, answer in the question's language, and return
   `not_found` when the passages do not contain the answer. Output is constrained to a
   JSON schema: status, answer, and citations of passage id plus quote.
4. **Server-side verification.** The JSON is parsed with a strict schema (invalid
   output is retried once, then reported as an error). Each citation must name a
   passage that was actually sent and quote it verbatim, allowing only for differences
   in whitespace, letter case and curly quotes; citations that do not are dropped. An
   answer left without a single valid citation is shown as "Not found in your
   documents." Markers are renumbered `[1]`, `[2]`, ... and each citation is resolved,
   on the server, to its document name and page number, so the model never states a
   page itself.
5. **Viewing a citation.** Clicking a marker or source opens the cited page's text
   with the quoted passage highlighted, with previous and next page navigation. The
   text comes from the stored copy made at ingestion; the uploaded PDF is never sent
   back to the browser.

Conversations are saved per user (and protected by the same row-level security as
documents), so earlier questions and their sources stay available.

## Evaluation

`backend/eval` measures the system on eight public documents: five Bangladesh Bank
foreign exchange circulars in English (1 to 122 pages), NBR's *Income Tax at a Glance*
(33 pages), and two Bangla Bangladesh Bank circulars. There are 42 questions, each
with every acceptable source (document and PDF page) and the key facts a correct
answer must contain:

| Category | Questions | What it tests |
| --- | --- | --- |
| answerable | 32 | English questions answered by English documents |
| cross_lingual | 3 | Bangla questions answered by English documents |
| legacy_font | 2 | Bangla questions answered by Bangla PDFs typed in a legacy Bijoy font (converted at ingestion) |
| not_found | 5 | questions whose answer is in no document |

Reported metrics: retrieval hit rate (an expected page is among the passages sent to
the model), citation accuracy (the answer cites an expected page; unanswered questions
count as misses), citation precision, key-fact accuracy, "not found" correctness, and
the rate of answerable questions wrongly reported as not found.

```bash
cd backend
uv run python -m eval.fetch     # downloads the PDFs and checks their SHA-256
uv run python -m eval.run       # writes eval/results/report.md and report.json
```

Run it against a separate database; it creates a temporary user, ingests the
documents through the real pipeline, asks every question through the real answering
service, and removes the user afterwards.

### Results

The latest committed run ([eval/results/report.md](backend/eval/results/report.md))
used the offline stand-in models (`LLM_PROVIDER=fake`), because no Gemini key was
available where it ran. The stand-ins have no language understanding, so these numbers
measure the pipeline and the keyword half of retrieval: a floor, not the system's real
quality.

| Metric | Offline baseline | With Gemini |
| --- | --- | --- |
| Retrieval hit rate | 86% (English questions: 94%) | run `LLM_PROVIDER=gemini` |
| Citation accuracy | 76% (English questions: 84%) | |
| Citation precision | 80% | |
| Key-fact accuracy | 43% | |
| "Not found" correctness | 60% | |
| False "not found" rate | 5% | |

What the baseline already shows:

- **Retrieval works on long documents.** Even with keyword-only matching, 94% of
  English questions retrieve an expected page, including questions about single
  sentences in the 122-page circular.
- **Every citation shown is verified.** Wrong citations come from the stand-in
  answerer picking the wrong sentence, not from invented sources.
- **Legacy-font Bangla circulars are now usable.** Before conversion, every question
  about them came back "not found"; now both are answered from the right circular
  (the false "not found" rate fell from 14% to 5%). The stand-in answerer then quotes
  the rate table's heading rather than the row with the figure, which a real model
  reads correctly, so the key-fact score for these needs the Gemini run.
- **Bangla questions about English documents need real embeddings.** The stand-in has
  no cross-language understanding, and now that the Bangla circulars are real Bangla,
  it prefers them for Bangla questions. Gemini's multilingual embeddings are what this
  category measures.

## Repository layout

```
backend/        FastAPI app, SQLAlchemy models, Alembic migrations, pytest suite
backend/eval/   Evaluation harness, questions, document manifest and latest report
frontend/       Next.js App Router app, Vitest unit tests, Playwright end-to-end tests
db/             Database role setup (local init script and a Neon SQL script)
docs/           Environment variable reference and security audit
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
  client address; uploads and questions per user. A daily token limit per user (with
  estimated cost recorded per day) caps model spending.
- **Prompt-injection defence.** Document text is treated as data, never instructions:
  the rules live in the system instruction; every passage is wrapped in markers whose
  closing tag carries a random per-request token, so a document cannot forge the end of
  its own block, and text imitating those markers is neutralized; earlier answers are
  never fed back into later prompts. Whatever the model returns is then checked as
  described above, so an answer the documents do not support is not shown. Tests use a
  malicious PDF ("ignore all previous instructions ...") with a simulated compromised
  model that obeys it, and confirm the server contains it; an optional live test sends
  the same document to Gemini. If Redis is down these endpoints refuse requests (fail closed).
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
  The admin page shows usage and estimated cost per user and per day; row-level
  security lets admins read usage totals but still not anyone's documents or
  conversations.
- **Input validation** with Pydantic on every request body; unknown fields are rejected.
  Validation errors never echo submitted values (FastAPI's default does, which would
  leak passwords).
- **No stack traces to clients.** Unexpected errors return a generic message and a
  request id; details go to the server log. Interactive API docs are off in production.
- **Headers.** The web app sends a per-request nonce Content-Security-Policy with
  `strict-dynamic`, plus HSTS, `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy` and `Permissions-Policy`. The API sends a deny-all CSP and the same
  set. CORS allows only the frontend origin.
- **No raw HTML.** Answers, quotes, page text and filenames are rendered as React text,
  never as HTML or Markdown; nothing uses `dangerouslySetInnerHTML`. Tests confirm that
  hostile markup in a server message or a model answer renders as text, and the CSP
  blocks images and connections to other sites, so injected Markdown images cannot leak
  data.
- **Least-privilege database access.** The API connects as a role that can read and
  write rows but cannot create, alter or drop tables; migrations use a separate owner
  role. The database port is never published.
- **No sensitive files are served.** The API has no static file routes; the web image
  contains only the built app. Secrets live in environment variables; only
  `.env.example` files are committed.
- **Dependencies** are pinned to exact versions with lock files and audited in CI.

The audit against the project's security checklist, with evidence for each item and
the remaining risks, is in [docs/security-audit.md](docs/security-audit.md). All ten
required items pass.

## Deployment (free tiers)

| Component | Service | Notes |
| --- | --- | --- |
| Web app | Vercel | Root directory `frontend`. Set `API_INTERNAL_URL`, `PROXY_SHARED_SECRET` and, for uploads over 4.5 MB, `VERCEL_SUPPORT_LARGE_REQUEST_BODY=1`. |
| API | Render (or Railway) | Docker service from `backend/Dockerfile`. Pre-deploy command `alembic upgrade head` with `MIGRATION_DATABASE_URL` set. Health check path `/api/health`. Render's free tier has no background workers, so set `WORKER_IN_PROCESS=true`. |
| Database | Neon | Enable pgvector by running `db/neon-roles.sql` as the owner after creating the `circularlens_app` role. |
| Redis | Upstash | Use the `rediss://` URL. |

## Limitations and next steps

- **Legacy Bangla conversion depends on one young package.** `bijoy-unicode` (MIT,
  pure Python, no dependencies) is pinned to an exact, hash-checked version and runs in
  the parser sandbox, but it is new and has a single maintainer; review its changes
  before upgrading. Rare conjuncts may convert imperfectly, and pages that mix Bijoy
  and Unicode Bangla are left as they are.
- **Not yet run against real services:** the Gemini integration (including the live
  prompt-injection test, `RUN_LIVE_TESTS=1`) and the Docker images. See the residual
  risks in [docs/security-audit.md](docs/security-audit.md).
- **Documents can be wrong or adversarial.** Verification guarantees that every cited
  claim is quoted from the user's documents, not that the documents are true. A
  document that states something false, or that is written to steer the model, can
  still be quoted accurately.
- **Citations show extracted text,** not the original page layout. Rendering page
  images would need a PDF renderer running in the same sandbox as the parser.
- **Scanned PDFs** without a text layer are rejected with a clear message; OCR is not
  supported yet.
- **Large documents crowd keyword search.** In the evaluation, the 122-page circular's
  many generic passages sometimes outrank a short circular's exact answer. Real
  embeddings reduce this; per-document diversity in re-ranking is a possible next step.
- **Search filtering at scale.** pgvector 0.8 or newer is recommended so that filtered
  vector searches keep scanning until enough of the user's own passages are found
  (the Docker image and Neon provide it).
- **Free-tier hosting.** Hosts sleep when idle, so the first request after a pause is
  slow, and an in-process worker sleeps with the API. Uploads above 4.5 MB on Vercel
  need the opt-in described above.
- **Account features** such as password reset, email verification and multi-factor
  authentication are not built.
- Uploaded files are stored in Postgres. That suits free tiers (no shared disk between
  services) but would move to object storage at larger scale.
