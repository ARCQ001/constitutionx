"""Scanned and mixed PDFs with local OCR — owner-approved direction (C4, O2), REQ-AIT-003.

The stand-in engine tests the page logic exactly; the last test runs real Tesseract + Poppler
and is skipped where they are not installed (reported, not hidden).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.workers.user_documents.chunks import chunk_pages
from app.workers.user_documents.ocr import find_ocr
from app.workers.user_documents.pdf import DocumentRejected, read_pages
from tests.ai_fakes import IMAGE_PAGE, pdf_bytes, scanned_pdf

TEXT = "Synthetic text page with enough characters to count as text."


class StandInOcr:
    """Reads only the pages listed, like an engine that can read some images and not others."""

    languages = "eng"

    def __init__(self, readable: dict[int, str]) -> None:
        self.readable = readable
        self.asked: list[int] = []

    def page_text(self, pdf: Path, number: int, workdir: Path) -> str:
        assert pdf.exists() and pdf.parent == workdir  # rendered from a private temp copy
        self.asked.append(number)
        return self.readable.get(number, "")


def read(pages: list[str], ocr: object | None) -> list[tuple[int, str]]:
    result = read_pages(pdf_bytes(pages), max_bytes=10**7, max_pages=50, ocr=ocr)  # type: ignore[arg-type]
    return [(p.number, p.status) for p in result]


def test_a_mixed_pdf_keeps_page_numbers_and_marks_ocr_and_unread_pages() -> None:
    ocr = StandInOcr({2: "Text recovered by OCR from the second page, synthetic."})

    pages = read([TEXT, IMAGE_PAGE, IMAGE_PAGE, ""], ocr)

    assert pages == [(1, "text"), (2, "ocr"), (3, "scanned"), (4, "empty")]
    assert ocr.asked == [2, 3]  # only image pages go to OCR


def test_ocr_text_is_chunked_with_its_original_page_number() -> None:
    ocr = StandInOcr({2: "Text recovered by OCR from the second page, synthetic."})
    pages = read_pages(pdf_bytes([IMAGE_PAGE, IMAGE_PAGE]), max_bytes=10**7, max_pages=5, ocr=ocr)  # type: ignore[arg-type]
    (chunk,) = chunk_pages("doc", pages)
    assert (chunk.page_from, chunk.page_to) == (2, 2)


def test_an_all_image_pdf_nobody_can_read_fails_honestly() -> None:
    with pytest.raises(DocumentRejected) as rejected:
        read([IMAGE_PAGE, IMAGE_PAGE], StandInOcr({}))
    assert rejected.value.reason == "no_text"


def test_without_ocr_image_pages_are_reported_not_read() -> None:
    assert read([TEXT, IMAGE_PAGE], None) == [(1, "text"), (2, "scanned")]


FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic_scan.jpg"


@pytest.mark.skipif(find_ocr() is None, reason="Tesseract and Poppler are not installed")
def test_real_ocr_reads_a_scanned_page_and_keeps_the_text_page_of_a_mixed_pdf() -> None:
    ocr = find_ocr()
    assert ocr is not None
    pdf = scanned_pdf(FIXTURE.read_bytes(), 1240, 400, text_page=TEXT)

    pages = read_pages(pdf, max_bytes=10**7, max_pages=5, ocr=ocr)

    assert [(p.number, p.status) for p in pages] == [(1, "ocr"), (2, "text")]
    assert "SCANNED PAGE" in pages[0].text.upper()
    assert "liberty" in pages[0].text.casefold()


@pytest.mark.skipif(find_ocr() is None, reason="Tesseract and Poppler are not installed")
def test_real_ocr_leaves_an_unreadable_image_unread() -> None:
    ocr = find_ocr()
    # A 2x2 grey image has no text: the page must stay "scanned" (not read).
    assert read([TEXT, IMAGE_PAGE], ocr) == [(1, "text"), (2, "scanned")]
