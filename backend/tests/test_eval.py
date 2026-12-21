import argparse
import json
from pathlib import Path

from eval.run import run
from eval.scoring import QuestionResult, Source, expand_expected, normalize_for_facts, summarize
from tests.conftest import superuser_execute
from tests.pdf_factory import CIRCULAR_PAGES, make_pdf

A1, A2, B1 = Source("a.pdf", 1), Source("a.pdf", 2), Source("b.pdf", 1)


def result(**overrides) -> QuestionResult:  # type: ignore[no-untyped-def]
    values = {
        "id": "q",
        "category": "answerable",
        "question": "?",
        "status": "answered",
        "answer": "The limit is USD 15,000.",
        "expected": [A1],
        "retrieved": [B1, A1],
        "cited": [A1],
        "facts": ["15000"],
    }
    values.update(overrides)
    return QuestionResult(**values)


def test_numbers_and_bangla_digits_are_normalised_for_fact_checks() -> None:
    assert normalize_for_facts("USD 15,000") == "usd 15000"
    assert normalize_for_facts("১৫,০০০ ডলার") == "15000 ডলার"
    assert normalize_for_facts("Tk. 2,50,000") == "tk. 250000"


def test_a_correct_answer_scores_on_every_measure() -> None:
    r = result()
    assert r.retrieval_hit and r.citation_correct and r.fact_correct


def test_citing_the_wrong_page_is_not_a_correct_citation() -> None:
    r = result(cited=[A2, B1])
    assert not r.citation_correct
    assert r.correct_citations == 0


def test_expected_sources_expand_to_document_pages() -> None:
    assert expand_expected([{"file": "a.pdf", "pages": [1, 2]}]) == [A1, A2]


def test_summary_counts_unanswered_questions_as_citation_misses() -> None:
    summary = summarize(
        [
            result(),
            result(status="not_found", answer="Not found.", cited=[]),
            result(category="not_found", expected=[], status="not_found", cited=[], facts=[]),
            result(category="not_found", expected=[], status="answered", cited=[B1], facts=[]),
        ]
    )
    assert summary.with_source == 2 and summary.without_source == 2
    assert summary.citation_accuracy == 0.5
    assert summary.answer_rate == 0.5
    assert summary.false_not_found_rate == 0.5
    assert summary.not_found_correctness == 0.5
    assert summary.citation_precision == 1.0


async def test_harness_runs_end_to_end_and_cleans_up(tmp_path: Path) -> None:
    docs = tmp_path / "documents"
    docs.mkdir()
    (docs / "circular.pdf").write_bytes(make_pdf(CIRCULAR_PAGES))
    manifest = tmp_path / "documents.json"
    manifest.write_text(json.dumps({"documents": [{"file": "circular.pdf"}]}))
    questions = tmp_path / "questions.json"
    questions.write_text(
        json.dumps(
            {
                "questions": [
                    {
                        "id": "limit",
                        "category": "answerable",
                        "question": "What is the limit for remittance of education fees abroad?",
                        "expected": [{"file": "circular.pdf", "pages": [1]}],
                        "facts": ["50000"],
                    },
                    {"id": "none", "category": "not_found", "question": "Capital of France?"},
                ]
            }
        )
    )
    report = tmp_path / "results" / "report.md"

    code = await run(
        argparse.Namespace(
            documents=docs,
            documents_manifest=manifest,
            questions=questions,
            report=report,
            keep=False,
        )
    )

    assert code == 0
    text = report.read_text()
    assert "| limit | answerable | answered | yes | yes | yes |" in text
    assert "| none | not_found | correct |" in text
    assert "offline stand-in models" in text
    data = json.loads(report.with_suffix(".json").read_text())
    assert data["summary"]["retrieval_hit_rate"] == 1.0
    # The temporary user and everything it owned are removed again.
    assert (
        superuser_execute("SELECT count(*) FROM users WHERE email LIKE %s", ("eval-%",))[0][0] == 0
    )
    assert superuser_execute("SELECT count(*) FROM chunks")[0][0] == 0
