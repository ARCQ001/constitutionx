"""The page numbers the approved PDF actually prints, read from each page's header and footer.

Most body pages print no number. Where one is printed it is recorded against that PDF page;
nothing is calculated here. (Every number found so far equals PDF page − 31, which is why the
owner accepted "PDF page − 31" as a *labelled derived reference* — still never a printed page.)

The pipeline's line reader groups a lone number with nearby note lines on a few pages, so the
bands are read here from pdfminer's own text lines.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from pdfminer.high_level import extract_pages
from pdfminer.layout import LAParams, LTLine, LTTextContainer, LTTextLine

_NUMBER = re.compile(r"\d{1,3}")
_BAND = 0.12  # the top and bottom 12% of the page height


def _lines(element: object) -> list[LTTextLine]:
    if isinstance(element, LTTextLine):
        return [element]
    if isinstance(element, LTTextContainer):
        return [line for child in element for line in _lines(child)]
    return []


def printed_page_numbers(pdf: Path, pdf_pages: Sequence[int]) -> dict[int, int]:
    """PDF page → the number printed in its header or footer, for pages that print one."""
    found: dict[int, int] = {}
    wanted = sorted(set(pdf_pages))
    for page_number, layout in zip(
        wanted,
        extract_pages(pdf, page_numbers=[p - 1 for p in wanted], laparams=LAParams()),
        strict=True,
    ):
        height, width = layout.height, layout.width
        lines = [ln for el in layout for ln in _lines(el) if ln.get_text().strip()]
        if not lines:
            continue
        # only the page's outermost line can be its folio: a lone number lower in the page is
        # a table cell (Appendix I's enclave tables are full of them)
        top = max(lines, key=lambda ln: ln.y1)
        bottom = min(lines, key=lambda ln: ln.y0)
        for line in {id(top): top, id(bottom): bottom}.values():
            text = line.get_text().strip()
            in_band = line.y1 > (1 - _BAND) * height or line.y0 < _BAND * height
            # a centred footer, or a header at the margin (PDF 34, 36, 175: top left)
            centred = abs((line.x0 + line.x1) / 2 - width / 2) < 0.1 * width
            at_margin = line.x0 < 0.15 * width or line.x1 > 0.85 * width
            if in_band and (centred or at_margin) and _NUMBER.fullmatch(text):
                found[page_number] = int(text)
    return found


def footnote_rules(pdf: Path, pdf_pages: Sequence[int]) -> dict[int, float]:
    """PDF page → the height of the rule printed above its notes, for pages that print one.

    The rule is a drawn horizontal line from the left margin, most of the text width long
    (36 → 312 pt). Tables are drawn with rectangles, so their borders are never taken for it.
    Where a page has several such lines, the notes are below the lowest.
    """
    found: dict[int, float] = {}
    wanted = sorted(set(pdf_pages))
    for page_number, layout in zip(
        wanted,
        extract_pages(pdf, page_numbers=[p - 1 for p in wanted], laparams=LAParams()),
        strict=True,
    ):
        rules = [
            item.y0
            for item in layout
            if isinstance(item, LTLine)
            and abs(item.y1 - item.y0) < 1
            and item.x0 < 0.15 * layout.width
            and item.x1 - item.x0 > 0.5 * layout.width
        ]
        if rules:
            found[page_number] = min(rules)
    return found
