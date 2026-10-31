"""Validating and reading a user's PDF — REQ-ING-009, REQ-AIT-003 (spec v3.5), ADR 0016.

The only place in ``app/`` that imports ``pdfminer`` (CI boundary check). The file is
untrusted input: it is checked by its bytes (``%PDF-`` header, size, page count), opened
with pdfminer only, never executed or rendered, and every failure becomes a fixed, honest
reason a user can read:

- not a PDF, empty, over the size or page limit;
- encrypted / password-protected, or text extraction not permitted;
- malformed (pdfminer cannot parse it).

Each page's text is extracted on its own. A page with almost no text is reported as
``scanned`` when it carries images (no OCR is run — ADR 0016 C4) or ``empty`` otherwise.
The extracted text is data: it is never interpreted, and the graph treats it exactly as
retrieved context (§33).
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from pdfminer.high_level import extract_pages
from pdfminer.layout import LAParams, LTFigure, LTImage, LTTextContainer
from pdfminer.pdfdocument import (
    PDFEncryptionError,
    PDFPasswordIncorrect,
    PDFTextExtractionNotAllowed,
)
from pdfminer.pdfparser import PDFSyntaxError
from pdfminer.psparser import PSException

from app.workers.user_documents.ocr import Ocr, ocr_reader

#: Below this many characters a page is treated as having no usable text.
MIN_PAGE_CHARS = 25

REASONS = {
    "not_pdf": "This file isn't a PDF.",
    "empty": "This file is empty.",
    "too_large": "This PDF is larger than the 10 MB limit.",
    "too_many_pages": "This PDF has more pages than the 100-page limit.",
    "encrypted": "This PDF is password-protected or encrypted, so it can't be read.",
    "malformed": "This PDF is damaged or not a valid PDF, so it can't be read.",
    "no_text": "No readable text was found: the pages are blank, or images that could not be read.",
    "expired": "The upload expired before it could be processed. Please upload it again.",
    "unavailable": "The document service was unavailable. Please upload it again later.",
}


class DocumentRejected(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Page:
    number: int
    text: str
    status: str  # "text" | "ocr" | "scanned" (image, not read) | "empty"


def check_bytes(content: bytes, *, max_bytes: int) -> None:
    """The cheap checks, before anything parses the file."""
    if not content:
        raise DocumentRejected("empty")
    if len(content) > max_bytes:
        raise DocumentRejected("too_large")
    if not content.lstrip()[:5] == b"%PDF-":
        raise DocumentRejected("not_pdf")


def _page(number: int, layout: object) -> Page:
    parts: list[str] = []
    pictures = False
    for element in layout:  # type: ignore[attr-defined]
        if isinstance(element, LTTextContainer):
            parts.append(element.get_text())
        elif isinstance(element, (LTImage, LTFigure)):
            pictures = True
    text = "\n".join(" ".join(line.split()) for line in "".join(parts).splitlines() if line.strip())
    if len(text) >= MIN_PAGE_CHARS:
        return Page(number, text, "text")
    return Page(number, "", "scanned" if pictures else "empty")


def read_pages(
    content: bytes, *, max_bytes: int, max_pages: int, ocr: Ocr | None = None
) -> list[Page]:
    """Every page's text and state, or :class:`DocumentRejected` with a fixed reason.

    With ``ocr``, each page without a text layer that carries images is read by local OCR and
    marked ``ocr`` when enough text comes back; otherwise it stays ``scanned`` (not read).
    """
    check_bytes(content, max_bytes=max_bytes)
    pages: list[Page] = []
    try:
        for number, layout in enumerate(
            extract_pages(io.BytesIO(content), laparams=LAParams()), start=1
        ):
            if number > max_pages:
                raise DocumentRejected("too_many_pages")
            pages.append(_page(number, layout))
    except (PDFPasswordIncorrect, PDFEncryptionError, PDFTextExtractionNotAllowed):
        raise DocumentRejected("encrypted") from None
    except (PDFSyntaxError, PSException, ValueError, KeyError, TypeError, AssertionError):
        raise DocumentRejected("malformed") from None
    if not pages:
        raise DocumentRejected("malformed")
    if ocr is not None and any(p.status == "scanned" for p in pages):
        pages = _with_ocr(ocr, content, pages)
    if not any(p.status in ("text", "ocr") for p in pages):
        raise DocumentRejected("no_text")
    return pages


def _with_ocr(ocr: Ocr, content: bytes, pages: list[Page]) -> list[Page]:
    read = ocr_reader(ocr, content)
    try:
        out = []
        for page in pages:
            if page.status != "scanned":
                out.append(page)
                continue
            text = read(page.number)
            out.append(Page(page.number, text, "ocr") if len(text) >= MIN_PAGE_CHARS else page)
        return out
    finally:
        read.close()  # type: ignore[attr-defined]
