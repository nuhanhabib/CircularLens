"""Conversion of legacy Bijoy-encoded Bangla to Unicode.

Many Bangla documents, including current Bangladesh Bank circulars, are typed in
Bijoy-era fonts (SutonnyMJ and similar). Those fonts draw Bangla shapes over Latin
code points, so the text extracted from the PDF is Latin letters: "বাংলাদেশ ব্যাংক"
comes out as "evsjv‡`k e¨vsK". Without conversion such documents cannot match Bangla
questions at all.

Conversion is applied per page and only when detection is confident: running the
converter over English text would turn it into nonsense, and some English pages (tables
of codes such as "227-L/80") look partly Bijoy. Words typed in an English font inside a
Bijoy page are kept as they are.

This runs inside the sandboxed parser process (see pdf.py), since the converter is
third-party code working on untrusted text.
"""

import bijoy_unicode

# A page is converted only if detection says "bijoy" with at least this confidence and
# finds at least this many Bijoy words. Genuine Bijoy pages in the evaluation documents
# score 0.84 to 0.97 with over 100 words; English pages that look partly Bijoy score
# far lower or come back as "mixed", which is never converted.
MIN_CONFIDENCE = 0.6
MIN_BIJOY_WORDS = 10


def is_bijoy(page: str) -> bool:
    detected = bijoy_unicode.detect_encoding(page)
    words = int(detected.get("detail", {}).get("bijoyWords", 0))
    return (
        detected.get("kind") == "bijoy"
        and float(detected.get("confidence", 0)) >= MIN_CONFIDENCE
        and words >= MIN_BIJOY_WORDS
    )


def convert_page(page: str) -> str:
    """Unicode text for a Bijoy page; any other page is returned unchanged."""
    if not is_bijoy(page):
        return page
    return bijoy_unicode.bijoy_to_unicode(page, keep_english=True)
