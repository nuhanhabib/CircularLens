"""Markdown report for an evaluation run."""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from eval.scoring import QuestionResult, Summary, summarize

CATEGORY_NOTES = {
    "answerable": "English question, English source",
    "cross_lingual": "Bangla question, English source",
    "legacy_font": "Bangla question, source in a legacy Bijoy-font PDF converted at ingestion",
    "not_found": "answer is in no document",
}


def percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.0f}%"


def _summary_rows(summary: Summary) -> list[tuple[str, str, str]]:
    return [
        (
            "Retrieval hit rate",
            percent(summary.retrieval_hit_rate),
            "an expected page is among the passages sent to the model",
        ),
        (
            "Citation accuracy",
            percent(summary.citation_accuracy),
            "the answer cites an expected document and page (unanswered counts as a miss)",
        ),
        (
            "Citation precision",
            percent(summary.citation_precision),
            "share of all citations given that point at an expected page",
        ),
        (
            "Key-fact accuracy",
            percent(summary.fact_accuracy),
            "the answer contains the expected figure or phrase",
        ),
        (
            '"Not found" correctness',
            percent(summary.not_found_correctness),
            'questions with no answer in the documents were answered "not found"',
        ),
        (
            'False "not found" rate',
            percent(summary.false_not_found_rate),
            'answerable questions wrongly answered "not found"',
        ),
    ]


def render_report(
    meta: dict[str, Any],
    documents: list[dict[str, Any]],
    results: Sequence[QuestionResult],
    summary: Summary,
) -> str:
    lines = ["# CircularLens evaluation report", ""]
    lines += [
        f"- Date: {meta['date']} (commit `{meta['commit']}`)",
        f"- Model provider: `{meta['provider']}`; embeddings `{meta['embedding_model']}`; "
        f"answers `{meta['answer_model']}`",
        f"- Retrieval: {meta['retrieval_candidates']} candidates per search, "
        f"{meta['answer_passages']} passages sent to the model",
        f"- Questions: {summary.questions} ({summary.with_source} with an expected source, "
        f"{summary.without_source} without); errors: {summary.errors}",
    ]
    if meta["provider"] != "gemini":
        lines += [
            "",
            "> This run used the offline stand-in models (`LLM_PROVIDER=fake`): word-hash "
            "embeddings and an extractive answerer with no language understanding. It "
            "measures the pipeline and the keyword half of retrieval, and is a floor, not "
            "the system's real quality. Run with `LLM_PROVIDER=gemini` for real numbers.",
        ]

    lines += ["", "## Summary", "", "| Metric | Result | Meaning |", "| --- | --- | --- |"]
    lines += [
        f"| {name} | {value} | {meaning} |" for name, value, meaning in _summary_rows(summary)
    ]
    if summary.mean_seconds is not None:
        lines += [
            "",
            f"Mean time per question: {summary.mean_seconds:.2f} s. "
            f"Tokens used by questions: {summary.total_tokens:,}.",
        ]

    lines += ["", "## By category", ""]
    lines += [
        "| Category | Questions | Retrieval hit | Citation accuracy | Key facts "
        "| Not-found correct |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    grouped: dict[str, list[QuestionResult]] = defaultdict(list)
    for result in results:
        grouped[result.category].append(result)
    for category in ("answerable", "cross_lingual", "legacy_font", "not_found"):
        if category not in grouped:
            continue
        s = summarize(grouped[category])
        lines.append(
            f"| {category} ({CATEGORY_NOTES[category]}) | {s.questions} | "
            f"{percent(s.retrieval_hit_rate)} | {percent(s.citation_accuracy)} | "
            f"{percent(s.fact_accuracy)} | {percent(s.not_found_correctness)} |"
        )

    lines += [
        "",
        "## Documents",
        "",
        "| File | Status | Pages | Chunks |",
        "| --- | --- | --- | --- |",
    ]
    for doc in documents:
        status = doc["status"] + (f": {doc['error']}" if doc.get("error") else "")
        lines.append(f"| {doc['file']} | {status} | {doc['pages'] or '-'} | {doc['chunks']} |")

    lines += [
        "",
        "## Questions",
        "",
        "| ID | Category | Outcome | Retrieved | Cited | Key fact |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        sourced = r.has_expected_source
        outcome = (
            r.status if sourced else ("correct" if r.not_found_correct else f"wrong ({r.status})")
        )
        lines.append(
            f"| {r.id} | {r.category} | {outcome} | "
            f"{_mark(r.retrieval_hit) if sourced else '-'} | "
            f"{_mark(r.citation_correct) if sourced else '-'} | "
            f"{_mark(r.fact_correct) if sourced else '-'} |"
        )
    lines.append("")
    return "\n".join(lines)


def _mark(value: bool) -> str:
    return "yes" if value else "no"
