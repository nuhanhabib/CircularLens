"""Run the evaluation and write a markdown report.

    python -m eval.fetch                        # once, to download the documents
    python -m eval.run [--documents DIR] [--report PATH] [--keep]

Uses the same settings as the API (DATABASE_URL, REDIS_URL is not needed,
LLM_PROVIDER, GEMINI_API_KEY, ...). Run it against a separate database: it creates a
temporary user, ingests the documents through the real pipeline, asks every question
through the real answering service, and deletes the user again unless --keep is given.
"""

import argparse
import asyncio
import json
import secrets
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.answering.service import AnswerService, AnswerUnavailableError
from app.core.config import Settings, get_settings
from app.db.scope import scope_to_user
from app.db.session import get_engine, get_sessionmaker
from app.ingestion.pipeline import ClaimedJob, IngestionPipeline
from app.llm.answers import build_answer_provider
from app.llm.embeddings import build_embedding_provider
from app.models import Document, User
from app.services.auth import create_user
from app.services.documents import create_document
from eval.report import render_report
from eval.scoring import QuestionResult, Source, expand_expected, summarize

EVAL_DIR = Path(__file__).resolve().parent


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


async def ingest(
    settings: Settings, user: User, documents_dir: Path, manifest: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    sessionmaker = get_sessionmaker()
    pipeline = IngestionPipeline(sessionmaker, settings, build_embedding_provider(settings))
    ingested = []
    for doc in manifest:
        path = documents_dir / doc["file"]
        if not path.exists():
            raise SystemExit(f"Missing {path}. Run `python -m eval.fetch` first.")
        async with sessionmaker() as db:
            await scope_to_user(db, user.id)
            created = await create_document(
                db, user, doc["file"], path.read_bytes(), max_documents=1000
            )
            await db.commit()
            document_id = created.id

        started = time.monotonic()
        await pipeline.process(ClaimedJob(document_id, user.id, attempt=1))
        async with sessionmaker() as db:
            await scope_to_user(db, user.id)
            record = await db.get(Document, document_id)
        if record is None:
            raise SystemExit(f"{doc['file']} disappeared during ingestion")
        ingested.append(
            {
                "file": doc["file"],
                "status": record.status.value,
                "pages": record.page_count,
                "chunks": record.chunk_count,
                "error": record.error_message,
                "seconds": round(time.monotonic() - started, 1),
            }
        )
        print(f"ingested {doc['file']}: {record.status.value}, {record.chunk_count} chunks")
    return ingested


async def ask_all(
    settings: Settings, user: User, questions: list[dict[str, Any]]
) -> list[QuestionResult]:
    service = AnswerService(
        settings, build_embedding_provider(settings), build_answer_provider(settings)
    )
    results = []
    for item in questions:
        started = time.monotonic()
        async with get_sessionmaker()() as db:
            await scope_to_user(db, user.id)
            try:
                outcome = await service.answer(db, user.id, item["question"])
                status: str = outcome.answer.status
                answer = outcome.answer.text
                retrieved = [Source(p.document_name, p.page_number) for p in outcome.passages]
                cited = [
                    Source(c.passage.document_name, c.passage.page_number)
                    for c in outcome.answer.citations
                ]
                tokens = outcome.usage.total
            except AnswerUnavailableError as exc:
                status, answer, retrieved, cited, tokens = "error", "", [], [], exc.usage.total
        result = QuestionResult(
            id=item["id"],
            category=item["category"],
            question=item["question"],
            status=status,
            answer=answer,
            expected=expand_expected(item.get("expected", [])),
            retrieved=retrieved,
            cited=cited,
            facts=item.get("facts", []),
            seconds=time.monotonic() - started,
            tokens=tokens,
        )
        results.append(result)
        print(f"{result.id}: {status}")
    return results


def _result_json(result: QuestionResult) -> dict[str, Any]:
    plain = {
        k: v for k, v in result.__dict__.items() if k not in ("expected", "retrieved", "cited")
    }
    return {
        **plain,
        "expected": [s.__dict__ for s in result.expected],
        "retrieved": [s.__dict__ for s in result.retrieved],
        "cited": [s.__dict__ for s in result.cited],
        "retrieval_hit": result.retrieval_hit,
        "citation_correct": result.citation_correct,
        "fact_correct": result.fact_correct,
    }


def git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        return out.stdout.strip()
    except Exception:
        return "unknown"


async def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    manifest = load_json(args.documents_manifest)["documents"]
    questions = load_json(args.questions)["questions"]

    async with get_sessionmaker()() as db:
        user = await create_user(
            db, f"eval-{uuid.uuid4().hex[:12]}@eval.invalid", secrets.token_urlsafe(24)
        )
        await db.commit()
    try:
        ingested = await ingest(settings, user, args.documents, manifest)
        results = await ask_all(settings, user, questions)
    finally:
        if not args.keep:
            async with get_sessionmaker()() as db:
                stale = await db.scalar(select(User).where(User.id == user.id))
                if stale is not None:
                    await db.delete(stale)  # documents, chunks and usage cascade
                    await db.commit()
        await get_engine().dispose()

    provider = settings.resolved_llm_provider
    meta = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "commit": git_commit(),
        "provider": provider,
        "embedding_model": settings.gemini_embedding_model
        if provider == "gemini"
        else "fake-hash-embedding",
        "answer_model": settings.gemini_answer_model
        if provider == "gemini"
        else "fake-extractive-answer",
        "retrieval_candidates": settings.retrieval_candidates,
        "answer_passages": settings.answer_passages,
    }
    summary = summarize(results)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(render_report(meta, ingested, results, summary), encoding="utf-8")
    raw = {
        "meta": meta,
        "documents": ingested,
        "summary": summary.__dict__,
        "results": [_result_json(r) for r in results],
    }
    args.report.with_suffix(".json").write_text(
        json.dumps(raw, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
    )
    print(f"report written to {args.report}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.run")
    parser.add_argument("--documents", type=Path, default=EVAL_DIR / "documents")
    parser.add_argument("--documents-manifest", type=Path, default=EVAL_DIR / "documents.json")
    parser.add_argument("--questions", type=Path, default=EVAL_DIR / "questions.json")
    parser.add_argument("--report", type=Path, default=EVAL_DIR / "results" / "report.md")
    parser.add_argument("--keep", action="store_true", help="keep the evaluation user and data")
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
