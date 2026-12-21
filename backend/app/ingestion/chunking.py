"""Splitting page text into overlapping, page-bound chunks.

Chunks never cross a page boundary, so every chunk has exactly one page number and a
citation can point at a single page. Neighbouring chunks share their last sentences,
so a passage that straddles a split is still found whole in one of them.
"""

import re
from dataclasses import dataclass

# Sentence ends in English and Bangla (the daari "।" and double daari "॥").
_SENTENCE_END = re.compile(r"(?<=[.!?।॥])\s+")


@dataclass(frozen=True)
class ChunkingConfig:
    target_chars: int = 1000
    max_chars: int = 1500
    overlap_chars: int = 200


@dataclass(frozen=True)
class TextChunk:
    page_number: int
    content: str


def chunk_pages(pages: list[str], config: ChunkingConfig | None = None) -> list[TextChunk]:
    config = config or ChunkingConfig()
    chunks: list[TextChunk] = []
    for page_number, text in enumerate(pages, start=1):
        chunks.extend(TextChunk(page_number, c) for c in chunk_text(text, config))
    return chunks


def chunk_text(text: str, config: ChunkingConfig) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    # Units in `current` that are not overlap copied from the previous chunk.
    fresh = 0

    for unit in _units(text, config.max_chars):
        if fresh and _length([*current, unit]) > config.target_chars:
            chunks.append(_join(current))
            current = _overlap_tail(current, config.overlap_chars)
            # Drop the overlap if it would push this chunk past the hard limit.
            if _length([*current, unit]) > config.max_chars:
                current = []
            fresh = 0
        current.append(unit)
        fresh += 1

    if fresh:
        chunks.append(_join(current))
    return chunks


def _units(text: str, max_chars: int) -> list[str]:
    """Sentences (and list lines), with anything longer than max_chars cut at spaces."""
    units: list[str] = []
    for line in text.split("\n"):
        for sentence in _SENTENCE_END.split(line.strip()):
            if sentence:
                units.extend(_hard_split(sentence, max_chars))
    return units


def _hard_split(sentence: str, max_chars: int) -> list[str]:
    pieces: list[str] = []
    while len(sentence) > max_chars:
        cut = sentence.rfind(" ", 0, max_chars)
        cut = cut if cut > max_chars // 2 else max_chars
        pieces.append(sentence[:cut].strip())
        sentence = sentence[cut:].strip()
    if sentence:
        pieces.append(sentence)
    return pieces


def _overlap_tail(units: list[str], overlap_chars: int) -> list[str]:
    tail: list[str] = []
    for unit in reversed(units):
        if _length([unit, *tail]) > overlap_chars:
            break
        tail.insert(0, unit)
    return tail


def _join(units: list[str]) -> str:
    return " ".join(units)


def _length(units: list[str]) -> int:
    return len(_join(units))
