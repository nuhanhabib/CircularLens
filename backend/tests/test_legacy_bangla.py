from httpx import AsyncClient

from app.ingestion.legacy_bangla import convert_page, is_bijoy
from app.ingestion.pdf import ParseLimits, extract_pages
from app.llm.answers import FakeAnswerProvider
from tests.conftest import ask, drain, register, superuser_execute, upload, use_answer_provider
from tests.pdf_factory import BIJOY_PAGES, CIRCULAR_PAGES, make_pdf

LIMITS = ParseLimits(max_pages=10, timeout_seconds=30, memory_mb=512)
BIJOY_TEXT = "\n".join(BIJOY_PAGES[0])


def test_bijoy_page_is_converted_to_unicode_bangla() -> None:
    converted = convert_page(BIJOY_TEXT)

    assert "বাংলাদেশ ব্যাংক" in converted
    assert "প্রধান কার্যালয়" in converted
    assert "৩৮. চাল রপ্তানিতে রপ্তানি প্রণোদনা ৩.০০" in converted


def test_english_words_inside_a_bijoy_page_are_kept() -> None:
    assert "Active Pharmaceuticals Ingredients (API)" in convert_page(BIJOY_TEXT)


def test_english_pages_are_never_converted() -> None:
    english = "\n".join(line for page in CIRCULAR_PAGES for line in page)
    assert not is_bijoy(english)
    assert convert_page(english) == english


def test_english_tables_that_look_partly_bijoy_are_left_alone() -> None:
    # From NBR's tax treaty table: codes like "227-L/80" resemble Bijoy text.
    table = (
        "Sl. No. Name of the Country Date of Signing SRO Date of effect in Bangladesh\n"
        "1. UK 08/08/1979 227-L/80 08/07/1980 01/07/1978\n"
        "2. Singapore 01/01/1980 124-L/82 21/04/1982 01/01/1980\n"
        "3. Sweden 03/05/1982 382-L/83 19/10/1983 01/07/1984"
    )
    assert convert_page(table) == table


def test_unicode_bangla_and_near_empty_pages_are_left_alone() -> None:
    unicode_page = "বাংলাদেশ ব্যাংক সকল তফসিলি ব্যাংককে জানাচ্ছে।"
    assert convert_page(unicode_page) == unicode_page
    assert (
        convert_page("Appendix-6 Paragraph 29(1)(a)(i) (i)")
        == "Appendix-6 Paragraph 29(1)(a)(i) (i)"
    )


def test_conversion_happens_inside_the_sandboxed_parser() -> None:
    [page] = extract_pages(make_pdf(BIJOY_PAGES), LIMITS)
    assert "বাংলাদেশ ব্যাংক" in page
    assert "evsjv" not in page


async def test_bangla_question_is_answered_from_a_bijoy_circular(
    client: AsyncClient, app, pipeline
) -> None:  # type: ignore[no-untyped-def]
    await register(client, "u@example.com")
    doc = await upload(client, make_pdf(BIJOY_PAGES), "export-incentives.pdf")
    await drain(pipeline)
    use_answer_provider(app, FakeAnswerProvider())

    answer = (await ask(client, "চাল রপ্তানিতে রপ্তানি প্রণোদনার হার কত?"))["answer"]

    assert answer["status"] == "answered"
    assert "৩.০০" in answer["content"]
    [citation] = answer["citations"]
    assert citation["document_id"] == doc["id"]
    assert citation["page_number"] == 1
    # The stored page text, which the citation viewer shows, is Unicode Bangla too.
    [(text,)] = superuser_execute(
        "SELECT text FROM document_pages WHERE document_id = %s", (doc["id"],)
    )
    assert "চাল রপ্তানিতে" in str(text)
