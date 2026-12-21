"""Scoring for the evaluation harness. Pure functions, no database or model calls.

Definitions (applied per question, then aggregated):
  * retrieval hit: at least one retrieved passage comes from an expected document
    and page. Measured on questions that have an expected source.
  * answered: the system gave an answer rather than "not found".
  * citation correct: the answer cites at least one expected document and page.
  * citation precision: of all citations given, the share pointing at an expected
    document and page.
  * fact correct: the answer contains at least one of the expected facts.
  * not-found correct: a question with no answer in the documents got "not found".
"""

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

_BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
# Commas, spaces and the like inside numbers ("15,000", "2,50,000", "15 000").
_NUMBER_SEPARATORS = re.compile(r"(?<=\d)[,\s\u00a0](?=\d)")


@dataclass(frozen=True)
class Source:
    file: str
    page: int


@dataclass
class QuestionResult:
    id: str
    category: str
    question: str
    status: str  # answered | not_found | error
    answer: str
    expected: list[Source]
    retrieved: list[Source]
    cited: list[Source]
    facts: list[str] = field(default_factory=list)
    seconds: float = 0.0
    tokens: int = 0

    @property
    def has_expected_source(self) -> bool:
        return bool(self.expected)

    @property
    def retrieval_hit(self) -> bool:
        return any(source in self.expected for source in self.retrieved)

    @property
    def answered(self) -> bool:
        return self.status == "answered"

    @property
    def citation_correct(self) -> bool:
        return any(source in self.expected for source in self.cited)

    @property
    def correct_citations(self) -> int:
        return sum(1 for source in self.cited if source in self.expected)

    @property
    def fact_correct(self) -> bool:
        if not self.facts:
            return False
        answer = normalize_for_facts(self.answer)
        return any(normalize_for_facts(fact) in answer for fact in self.facts)

    @property
    def not_found_correct(self) -> bool:
        return not self.has_expected_source and self.status == "not_found"


def normalize_for_facts(text: str) -> str:
    text = unicodedata.normalize("NFC", text).translate(_BANGLA_DIGITS).casefold()
    text = _NUMBER_SEPARATORS.sub("", text)
    return " ".join(text.split())


def expand_expected(expected: Iterable[dict[str, Any]]) -> list[Source]:
    return [Source(item["file"], page) for item in expected for page in item["pages"]]


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


@dataclass(frozen=True)
class Summary:
    questions: int
    with_source: int
    without_source: int
    retrieval_hit_rate: float | None
    answer_rate: float | None
    citation_accuracy: float | None
    citation_precision: float | None
    fact_accuracy: float | None
    not_found_correctness: float | None
    false_not_found_rate: float | None
    errors: int
    mean_seconds: float | None
    total_tokens: int


def summarize(results: Sequence[QuestionResult]) -> Summary:
    sourced = [r for r in results if r.has_expected_source]
    unsourced = [r for r in results if not r.has_expected_source]
    answered = [r for r in sourced if r.answered]
    citations = sum(len(r.cited) for r in answered)
    return Summary(
        questions=len(results),
        with_source=len(sourced),
        without_source=len(unsourced),
        retrieval_hit_rate=ratio(sum(r.retrieval_hit for r in sourced), len(sourced)),
        answer_rate=ratio(len(answered), len(sourced)),
        # Measured over every question with a source, so unanswered ones count as
        # misses: a system that answers rarely cannot score well by being cautious.
        citation_accuracy=ratio(sum(r.citation_correct for r in sourced), len(sourced)),
        citation_precision=ratio(sum(r.correct_citations for r in answered), citations),
        fact_accuracy=ratio(sum(r.fact_correct for r in sourced), len(sourced)),
        not_found_correctness=ratio(sum(r.not_found_correct for r in unsourced), len(unsourced)),
        false_not_found_rate=ratio(sum(r.status == "not_found" for r in sourced), len(sourced)),
        errors=sum(r.status == "error" for r in results),
        mean_seconds=sum(r.seconds for r in results) / len(results) if results else None,
        total_tokens=sum(r.tokens for r in results),
    )
