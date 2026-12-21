"""Cleaning of extracted page text, for English and Bangla."""

import re
import unicodedata
from collections import Counter

# Zero-width characters that only get in the way. ZWJ (U+200D) and ZWNJ (U+200C) are
# kept: Bangla uses them to control how consonant clusters are drawn.
_INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u2060\ufeff"), None)

_LATIN_HYPHEN_BREAK = re.compile(r"([A-Za-z])-\n([a-z])")
_INLINE_SPACE = re.compile(r"[^\S\n]+")
_MANY_BLANK_LINES = re.compile(r"\n{3,}")

# "Page 3", "Page 3 of 10", "- 3 -", "3", "পৃষ্ঠা ৩"
_PAGE_NUMBER_LINE = re.compile(
    r"^\s*(?:(?:page|pg\.?|পৃষ্ঠা)\s*)?[-\u2013(]?\s*[0-9\u09e6-\u09ef]{1,4}\s*"
    r"(?:(?:of|/)\s*[0-9\u09e6-\u09ef]{1,4})?\s*[-\u2013)]?\s*$",
    re.IGNORECASE,
)

# Lines this close to the top or bottom of a page are header/footer candidates.
_EDGE_LINES = 2
# A candidate repeated on at least this share of pages is treated as boilerplate.
_BOILERPLATE_SHARE = 0.6


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).translate(_INVISIBLE)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _LATIN_HYPHEN_BREAK.sub(r"\1\2", text)
    lines = [_INLINE_SPACE.sub(" ", line).strip() for line in text.split("\n")]
    return _MANY_BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


def clean_pages(raw_pages: list[str]) -> list[str]:
    """Normalize every page and drop running headers, footers and page numbers."""
    pages = [normalize(page) for page in raw_pages]
    boilerplate = _repeated_edge_lines(pages)
    return [_strip_boilerplate(page, boilerplate) for page in pages]


def _edge_lines(page: str) -> list[str]:
    lines = [line for line in page.split("\n") if line]
    return lines[:_EDGE_LINES] + lines[-_EDGE_LINES:]


def _signature(line: str) -> str:
    # Exact (case-insensitive) matches only. Numbered lines such as "Page 3 of 10" are
    # caught by _PAGE_NUMBER_LINE instead; ignoring digits here would also discard
    # genuine body lines that differ only by a number.
    return line.casefold()


def _repeated_edge_lines(pages: list[str]) -> set[str]:
    if len(pages) < 3:
        return set()
    counts = Counter(
        sig for page in pages for sig in {_signature(line) for line in _edge_lines(page)}
    )
    threshold = max(2, int(len(pages) * _BOILERPLATE_SHARE))
    return {sig for sig, n in counts.items() if n >= threshold}


def _strip_boilerplate(page: str, boilerplate: set[str]) -> str:
    lines = page.split("\n")
    non_empty = [i for i, line in enumerate(lines) if line]
    edges = set(non_empty[:_EDGE_LINES] + non_empty[-_EDGE_LINES:])
    kept = [
        line
        for i, line in enumerate(lines)
        if not (i in edges and (_signature(line) in boilerplate or _PAGE_NUMBER_LINE.match(line)))
    ]
    return _MANY_BLANK_LINES.sub("\n\n", "\n".join(kept)).strip()
