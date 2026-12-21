"""Builds small, valid PDFs for tests without any extra dependency."""

import io


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(pages: list[list[str]]) -> bytes:
    """One inner list per page; each string is drawn as a line of Helvetica text."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog = add(b"")  # filled in once the page tree number is known
    page_tree = add(b"")
    # WinAnsiEncoding covers the Latin-1 and Windows-1252 characters that legacy Bijoy
    # Bangla text is made of (such as "‡", "¨" and "©").
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")

    page_ids = []
    for lines in pages:
        ops = ["BT", "/F1 11 Tf", "14 TL", "50 780 Td"]
        for line in lines:
            ops.append(f"({_escape(line)}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops).encode("cp1252")
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        page_ids.append(
            add(
                b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 595 842] "
                b"/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>"
                % (page_tree, font, content)
            )
        )

    kids = b" ".join(b"%d 0 R" % i for i in page_ids)
    objects[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % page_tree
    objects[page_tree - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_ids))

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(
        b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objects) + 1, catalog, xref)
    )
    return out.getvalue()


def make_encrypted_pdf(pages: list[list[str]], password: str) -> bytes:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf(pages))))
    writer.encrypt(user_password=password, owner_password=password + "-owner")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


CIRCULAR_PAGES = [
    [
        "BANGLADESH BANK",
        "Foreign Exchange Policy Department",
        "FE Circular No. 12",
        "All authorised dealers are hereby informed that the limit for remittance",
        "of education fees abroad is raised to USD 50,000 per student per year.",
        "Page 1 of 3",
    ],
    [
        "BANGLADESH BANK",
        "Foreign Exchange Policy Department",
        "Authorised dealers must verify the admission letter and the fee invoice",
        "before effecting any remittance under this circular.",
        "Page 2 of 3",
    ],
    [
        "BANGLADESH BANK",
        "Foreign Exchange Policy Department",
        "This circular comes into force with immediate effect.",
        "Page 3 of 3",
    ],
]


# Lines from Bangladesh Bank FEPD-1 Circular No. 17 (2026), typed in a Bijoy font, as
# a PDF text extractor returns them. Converted, they read as Bangla about export
# incentives for rice and potatoes.
BIJOY_PAGES = [
    [
        "evsjv‡`k e¨vsK",
        "cÖavb Kvh©vjq",
        "2026-2027 A_©eQ‡i ißvwbi wecix‡Z ißvwb cÖ‡Yv`bv/bM` mnvqZv cÖ`vb|",
        "12. Avjy ißvwb Lv‡Z ißvwb cÖ‡Yv`bv 10.00",
        "38. Pvj ißvwb‡Z ißvwb cÖ‡Yv`bv 3.00",
        "24. Active Pharmaceuticals Ingredients (API) ißvwbi wecix‡Z ißvwb cÖ‡Yv`bv 5.00",
    ]
]
