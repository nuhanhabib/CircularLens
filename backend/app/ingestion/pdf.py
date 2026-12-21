"""PDF checks and text extraction.

Uploaded files are untrusted. They are never executed or served back; their bytes are
only read by pypdf, a pure-Python parser, and that happens in a short-lived child
process with a wall-clock timeout and memory and CPU limits. A file built to hang the
parser or exhaust memory takes down only that child.
"""

import io
import logging
import multiprocessing as mp
import resource
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.connection import Connection

logger = logging.getLogger(__name__)

PDF_MAGIC = b"%PDF-"
# The PDF header may be preceded by a little junk; readers accept it within 1 KB.
_HEADER_SEARCH_BYTES = 1024


class PdfError(Exception):
    """A problem with the file itself. The message is safe to show to the user."""


def looks_like_pdf(data: bytes) -> bool:
    return PDF_MAGIC in data[:_HEADER_SEARCH_BYTES]


@dataclass(frozen=True)
class ParseLimits:
    max_pages: int
    timeout_seconds: int
    memory_mb: int


PageReader = Callable[[bytes, int], list[str]]


def extract_pages(data: bytes, limits: ParseLimits) -> list[str]:
    """Return the text of each page, in order, with legacy Bijoy-encoded Bangla
    converted to Unicode. Raises PdfError."""
    return run_isolated(_read_and_convert_pages, data, limits)


def run_isolated(reader: PageReader, data: bytes, limits: ParseLimits) -> list[str]:
    """Run reader(data, max_pages) in a resource-limited child process.

    A fresh interpreter is spawned rather than forked, so the child shares no state
    (database connections, event loop) with the service.
    """
    ctx = mp.get_context("spawn")
    receiver, sender = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_child_main, args=(reader, data, limits, sender), daemon=True)
    child.start()
    sender.close()
    try:
        if not receiver.poll(limits.timeout_seconds):
            raise PdfError("The PDF took too long to read. It may be damaged or unusually complex.")
        kind, payload = receiver.recv()
    except EOFError:
        # The child died without answering: typically it hit the memory limit.
        raise PdfError("The PDF could not be read within the allowed resources.") from None
    finally:
        receiver.close()
        child.join(timeout=1)
        if child.is_alive():
            child.kill()
            child.join()

    if kind == "error":
        raise PdfError(payload)
    return payload  # type: ignore[no-any-return]


def _child_main(reader: PageReader, data: bytes, limits: ParseLimits, sender: Connection) -> None:
    _apply_resource_limits(limits)
    try:
        sender.send(("ok", reader(data, limits.max_pages)))
    except PdfError as exc:
        sender.send(("error", str(exc)))
    except MemoryError:
        sender.send(("error", "The PDF could not be read within the allowed resources."))
    except Exception:  # Any parser failure means the file is not usable.
        sender.send(("error", "The file could not be read as a PDF. It may be damaged."))
    finally:
        sender.close()


def _apply_resource_limits(limits: ParseLimits) -> None:
    memory = limits.memory_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    cpu = limits.timeout_seconds + 5
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))


def _read_and_convert_pages(data: bytes, max_pages: int) -> list[str]:
    from app.ingestion.legacy_bangla import convert_page  # imported in the child only

    return [convert_page(page) for page in _read_pages(data, max_pages)]


def _read_pages(data: bytes, max_pages: int) -> list[str]:
    from pypdf import PdfReader  # imported in the child only
    from pypdf.errors import FileNotDecryptedError

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        # Many "protected" PDFs only restrict printing and open with an empty password.
        try:
            if not reader.decrypt(""):
                raise PdfError("The PDF is password-protected. Upload an unprotected copy.")
        except FileNotDecryptedError:
            raise PdfError("The PDF is password-protected. Upload an unprotected copy.") from None

    page_count = len(reader.pages)
    if page_count == 0:
        raise PdfError("The PDF has no pages.")
    if page_count > max_pages:
        raise PdfError(f"The PDF has {page_count} pages; the limit is {max_pages}.")
    return [page.extract_text() or "" for page in reader.pages]
