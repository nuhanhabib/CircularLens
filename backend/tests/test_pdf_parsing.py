import time

import pytest

from app.ingestion.pdf import ParseLimits, PdfError, extract_pages, looks_like_pdf, run_isolated
from tests import sandbox_targets
from tests.pdf_factory import CIRCULAR_PAGES, make_encrypted_pdf, make_pdf

LIMITS = ParseLimits(max_pages=10, timeout_seconds=20, memory_mb=512)


def test_extracts_text_page_by_page() -> None:
    pages = extract_pages(make_pdf(CIRCULAR_PAGES), LIMITS)

    assert len(pages) == 3
    assert "USD 50,000" in pages[0]
    assert "admission letter" in pages[1]


def test_recognizes_pdf_by_content_not_name() -> None:
    assert looks_like_pdf(make_pdf([["x"]]))
    assert not looks_like_pdf(b"MZ\x90\x00 an executable")
    assert not looks_like_pdf(b"<html><script>alert(1)</script></html>")


def test_rejects_garbage_with_a_pdf_header() -> None:
    with pytest.raises(PdfError, match="could not be read"):
        extract_pages(b"%PDF-1.7\n this is not really a pdf", LIMITS)


def test_rejects_password_protected_files() -> None:
    with pytest.raises(PdfError, match="password-protected"):
        extract_pages(make_encrypted_pdf(CIRCULAR_PAGES, "secret"), LIMITS)


def test_opens_files_encrypted_with_an_empty_password() -> None:
    pages = extract_pages(make_encrypted_pdf(CIRCULAR_PAGES, ""), LIMITS)
    assert "USD 50,000" in pages[0]


def test_enforces_the_page_limit() -> None:
    many = make_pdf([[f"page {i}"] for i in range(12)])
    with pytest.raises(PdfError, match="12 pages; the limit is 10"):
        extract_pages(many, LIMITS)


def test_a_hanging_parser_is_killed_at_the_timeout() -> None:
    quick = ParseLimits(max_pages=10, timeout_seconds=2, memory_mb=512)
    started = time.monotonic()
    with pytest.raises(PdfError, match="too long"):
        run_isolated(sandbox_targets.hang, b"", quick)
    assert time.monotonic() - started < 10


def test_a_parser_that_exhausts_memory_is_contained() -> None:
    with pytest.raises(PdfError, match="allowed resources"):
        run_isolated(sandbox_targets.allocate_without_limit, b"", LIMITS)
