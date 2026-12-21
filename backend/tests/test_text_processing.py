import itertools

from app.ingestion.chunking import ChunkingConfig, chunk_pages, chunk_text
from app.ingestion.text import clean_pages, normalize

BANGLA_SENTENCE = "বাংলাদেশ ব্যাংক সকল তফসিলি ব্যাংককে জানাচ্ছে।"


class TestNormalize:
    def test_composes_bangla_to_nfc(self) -> None:
        decomposed = "\u09c7\u09be"  # e-kar + aa-kar, which NFC composes to o-kar
        assert normalize(decomposed) == "\u09cb"

    def test_keeps_joiners_bangla_needs_and_drops_invisible_noise(self) -> None:
        text = "র\u200dয\u200c্য soft\u00adhyphen zero\u200bwidth"
        cleaned = normalize(text)
        assert "\u200d" in cleaned and "\u200c" in cleaned
        assert "softhyphen" in cleaned and "zerowidth" in cleaned

    def test_rejoins_english_words_split_across_lines(self) -> None:
        assert normalize("the regu-\nlation applies") == "the regulation applies"

    def test_collapses_spacing(self) -> None:
        assert normalize("a   b\t c\n\n\n\nd") == "a b c\n\nd"


class TestCleanPages:
    def test_removes_running_headers_and_page_numbers(self) -> None:
        pages = [
            f"BANGLADESH BANK\nHead Office, Dhaka\nBody text {n}.\nPage {n} of 4"
            for n in range(1, 5)
        ]
        cleaned = clean_pages(pages)
        assert cleaned == [f"Body text {n}." for n in range(1, 5)]

    def test_removes_bangla_page_numbers(self) -> None:
        bodies = [f"{BANGLA_SENTENCE} অনুচ্ছেদ {n}" for n in ("এক", "দুই", "তিন")]
        pages = [f"{body}\nপৃষ্ঠা {d}" for body, d in zip(bodies, ("১", "২", "৩"), strict=True)]
        assert clean_pages(pages) == bodies

    def test_keeps_repeated_lines_in_the_body_of_the_page(self) -> None:
        pages = [
            "\n".join([f"Heading {n}", f"Intro {n}", "See section 4.", f"Detail {n}", f"End {n}"])
            for n in range(5)
        ]
        assert all("See section 4." in page for page in clean_pages(pages))

    def test_keeps_body_lines_that_differ_only_by_number(self) -> None:
        pages = [f"Rule {n} applies.\nPage {n}" for n in range(1, 5)]
        assert clean_pages(pages) == [f"Rule {n} applies." for n in range(1, 5)]

    def test_short_documents_keep_their_first_lines(self) -> None:
        assert clean_pages(["Title\nBody"]) == ["Title\nBody"]


class TestChunking:
    config = ChunkingConfig(target_chars=200, max_chars=300, overlap_chars=60)

    def test_chunks_never_cross_pages(self) -> None:
        pages = ["Alpha sentence. " * 30, "Beta sentence. " * 30]
        chunks = chunk_pages(pages, self.config)
        assert {c.page_number for c in chunks} == {1, 2}
        assert all("Beta" not in c.content for c in chunks if c.page_number == 1)

    def test_chunk_sizes_respect_the_maximum(self) -> None:
        text = " ".join(f"Sentence number {i} is here." for i in range(200))
        assert all(len(c) <= self.config.max_chars for c in chunk_text(text, self.config))

    def test_neighbouring_chunks_overlap(self) -> None:
        text = " ".join(f"Sentence {i}." for i in range(100))
        chunks = chunk_text(text, self.config)
        assert len(chunks) > 2
        for first, second in itertools.pairwise(chunks):
            assert first.split(". ")[-1].rstrip(".") in second

    def test_every_sentence_is_kept(self) -> None:
        sentences = [f"Fact {i} is true." for i in range(80)]
        joined = " ".join(chunk_text(" ".join(sentences), self.config))
        assert all(s in joined for s in sentences)

    def test_splits_bangla_on_daari(self) -> None:
        text = " ".join([BANGLA_SENTENCE] * 12)
        chunks = chunk_text(text, self.config)
        assert len(chunks) > 1
        assert all(c.endswith("।") for c in chunks)

    def test_cuts_overlong_sentences(self) -> None:
        text = "word " * 400
        chunks = chunk_text(text, self.config)
        assert all(len(c) <= self.config.max_chars for c in chunks)
        assert sum(c.count("word") for c in chunks) >= 400

    def test_identical_text_is_not_dropped_as_overlap(self) -> None:
        text = " ".join(["Same sentence repeated here."] * 40)
        joined = " ".join(chunk_text(text, self.config))
        assert joined.count("Same sentence repeated here.") >= 40

    def test_empty_pages_produce_no_chunks(self) -> None:
        assert chunk_pages(["", "  "], self.config) == []
