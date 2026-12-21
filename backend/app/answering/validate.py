"""Server-side checks on the model's answer.

Structured output guarantees JSON of the right shape, not truthful content. Before an
answer reaches the user:
  * it is parsed with a strict schema (unknown passage ids, oversized fields rejected);
  * every citation must quote, verbatim up to whitespace and quote marks, the passage
    it names; citations that do not are dropped;
  * an answer left with no valid citation is reported as "not found", so a claim the
    documents do not support is never shown as an answer;
  * citation markers are rewritten from passage ids to numbers, and unsupported
    markers are removed.
"""

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.retrieval.search import Passage

logger = logging.getLogger(__name__)

MIN_QUOTE_CHARS = 8
MAX_ANSWER_CHARS = 6000

NOT_FOUND_EN = "Not found in your documents."
NOT_FOUND_BN = "আপনার নথিতে এর উত্তর পাওয়া যায়নি।"

_MARKER = re.compile(r"\[\s*(P\d+(?:\s*[,;]\s*P\d+)*)\s*\]", re.IGNORECASE)
_SPACE = re.compile(r"\s+")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([.,;:!?।])")
_BANGLA = re.compile(r"[\u0980-\u09ff]")
_PUNCTUATION_MAP = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"}
)


class InvalidModelOutputError(Exception):
    pass


class _ModelCitation(BaseModel):
    passage: str = Field(max_length=16)
    quote: str = Field(max_length=2000)


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")

    status: Literal["answered", "not_found"]
    answer: str = Field(max_length=MAX_ANSWER_CHARS)
    citations: list[_ModelCitation] = Field(default_factory=list, max_length=20)


@dataclass(frozen=True)
class VerifiedCitation:
    number: int
    passage: Passage
    quote: str


@dataclass(frozen=True)
class VerifiedAnswer:
    status: Literal["answered", "not_found"]
    text: str
    citations: list[VerifiedCitation] = field(default_factory=list)


def parse_model_output(raw: str) -> ModelAnswer:
    try:
        return ModelAnswer.model_validate_json(raw)
    except ValidationError as exc:
        raise InvalidModelOutputError(str(exc)) from exc


def not_found_message(question: str) -> str:
    return NOT_FOUND_BN if _BANGLA.search(question) else NOT_FOUND_EN


def normalize_for_match(text: str) -> str:
    text = unicodedata.normalize("NFC", text).translate(_PUNCTUATION_MAP)
    return _SPACE.sub(" ", text).strip().casefold()


def verify_answer(
    answer: ModelAnswer, passages: dict[str, Passage], question: str
) -> VerifiedAnswer:
    not_found = VerifiedAnswer("not_found", not_found_message(question))
    if answer.status == "not_found":
        return not_found

    numbers: dict[str, int] = {}
    citations: list[VerifiedCitation] = []
    for citation in answer.citations:
        passage_id = citation.passage.strip().upper()
        passage = passages.get(passage_id)
        if passage is None or passage_id in numbers:
            continue
        quote = normalize_for_match(citation.quote)
        if len(quote) < MIN_QUOTE_CHARS or quote not in normalize_for_match(passage.content):
            logger.info("dropped citation that does not match passage %s", passage_id)
            continue
        numbers[passage_id] = len(numbers) + 1
        citations.append(
            VerifiedCitation(numbers[passage_id], passage, _SPACE.sub(" ", citation.quote).strip())
        )

    text = _rewrite_markers(answer.answer, numbers).strip()
    if not citations or not text:
        logger.info("answer had no verifiable citation; reporting not found")
        return not_found
    return VerifiedAnswer("answered", text, citations)


def _rewrite_markers(text: str, numbers: dict[str, int]) -> str:
    def replace(match: re.Match[str]) -> str:
        ids = [part.strip().upper() for part in re.split(r"[,;]", match.group(1))]
        kept = sorted({numbers[i] for i in ids if i in numbers})
        return "".join(f"[{n}]" for n in kept)

    rewritten = _MARKER.sub(replace, text)
    rewritten = _SPACE_BEFORE_PUNCT.sub(r"\1", re.sub(r"[ \t]{2,}", " ", rewritten))
    return rewritten
