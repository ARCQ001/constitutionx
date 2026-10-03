"""Rendering runs into the REQ-CNT-010 text form (ADR 0012, A3).

The rules, applied identically to Article paragraphs and to notes:

1. Lines are joined with one space, except after a line that ends with a
   hyphen or an em dash, which joins with nothing (the printed character is
   kept either way).
2. Whitespace runs become one space: the PDF's justification spacing is not
   text. Leading and trailing whitespace goes.
3. Italic text is written ``_…_`` (H2). A space between two italic characters
   stays inside the italic stretch. A stretch with no letter or digit in it —
   an italic dash or full stop — is written plainly: it carries no meaning.
4. Bold is not marked: an Article's bold heading is carried as its title.
5. A marker becomes the token the caller supplies (``[^n]``, A3); a marker
   where none is expected is an error.

Nothing else changes: spelling, punctuation, brackets, asterisks and numbering
are reproduced exactly as the text layer prints them (H5).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from scripts.part_iii.model import Run

#: The caller's token for a marker, given the page it is on and its label.
MarkerToken = Callable[[int, str], str]


class RenderError(Exception):
    """Text the renderer cannot reproduce faithfully."""


@dataclass(frozen=True, slots=True)
class _Piece:
    text: str
    italic: bool = False
    token: bool = False


def _joins_tight(previous_text: str) -> bool:
    end = previous_text.rstrip()
    return end.endswith(("-", "—"))


def _trim_trailing_space(pieces: list[_Piece]) -> None:
    """Drop whitespace before a tight join: "etc.—" + "(1)" is "etc.—(1)"."""
    while pieces and not pieces[-1].token and pieces[-1].text != pieces[-1].text.rstrip():
        trimmed = pieces[-1].text.rstrip()
        if trimmed:
            pieces[-1] = _Piece(trimmed, pieces[-1].italic)
            return
        pieces.pop()


def _pieces(lines: Sequence[tuple[int, Sequence[Run]]], marker: MarkerToken | None) -> list[_Piece]:
    pieces: list[_Piece] = []
    previous_text = ""
    for index, (page, runs) in enumerate(lines):
        if index and _joins_tight(previous_text):
            _trim_trailing_space(pieces)
        elif index:
            pieces.append(_Piece(" "))
        for run in runs:
            if run.is_marker:
                if marker is None:
                    raise RenderError(f"PDF page {page}: a marker where none is expected")
                pieces.append(_Piece(marker(page, run.label), token=True))
            elif "_" in run.text:
                raise RenderError(f"PDF page {page}: '_' in the source collides with italics")
            else:
                pieces.append(_Piece(run.text, run.italic and not run.symbol))
        previous_text = "".join(run.text for run in runs if not run.is_marker) or previous_text
    return pieces


def _append(out: list[_Piece], text: str, italic: bool) -> None:
    if out and not out[-1].token and out[-1].italic == italic:
        out[-1] = _Piece(out[-1].text + text, italic)
    else:
        out.append(_Piece(text, italic))


def _collapse(pieces: Sequence[_Piece]) -> list[_Piece]:
    """Rule 2, keeping a space italic only between two italic characters."""
    out: list[_Piece] = []
    pending_space = False
    last_italic: bool | None = None
    for piece in pieces:
        if piece.token:
            if pending_space and out:
                _append(out, " ", False)
            out.append(piece)
            pending_space, last_italic = False, None
            continue
        for char in piece.text:
            if char.isspace():
                pending_space = True
                continue
            if pending_space and out:
                _append(out, " ", bool(last_italic) and piece.italic)
            pending_space = False
            _append(out, char, piece.italic)
            last_italic = piece.italic
    return out


def _write(piece: _Piece) -> str:
    if piece.token or not piece.italic or not any(char.isalnum() for char in piece.text):
        return piece.text
    return f"_{piece.text}_"


def render(lines: Sequence[tuple[int, Sequence[Run]]], marker: MarkerToken | None = None) -> str:
    """The lines as one REQ-CNT-010 paragraph (or note text)."""
    return "".join(_write(piece) for piece in _collapse(_pieces(lines, marker))).strip()


def tight_joins(lines: Sequence[Sequence[Run]]) -> list[str]:
    """Where a line ending in a hyphen joins the next with no space (for review)."""
    joins: list[str] = []
    texts = ["".join(run.text for run in runs if not run.is_marker) for runs in lines]
    for upper, lower in zip(texts, texts[1:], strict=False):
        if upper.rstrip().endswith("-"):
            joins.append(f"{upper.split()[-1]}{lower.split()[0] if lower.split() else ''}")
    return joins
