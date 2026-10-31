"""Fake AI providers and a tiny PDF writer for the AI Teacher tests — ADR 0016.

The fakes record every call so a test can state exactly which provider calls happened; no
network is ever touched. ``pdf_bytes`` writes a minimal, valid PDF (one text line per page)
so document tests need no PDF library beyond the one under test.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel

from app.ai.client import Generated, Usage
from app.ai.retrieval import Match, Vector
from app.ai.schemas.ai_teacher import Condensed, ModelAnswer, ModelClaim

T = TypeVar("T", bound=BaseModel)
USAGE = Usage("fake-model", 10, 5, 0, 1)


def answer(*claims: tuple[str, list[str]], text: str = "Answer.", **changes: Any) -> ModelAnswer:
    values: dict[str, Any] = {
        "answer": text,
        "claims": [ModelClaim(text=t, chunk_ids=ids) for t, ids in claims],
        "confidence": "high",
        "insufficient_evidence": False,
        "needs_clarification": False,
        "clarifying_question": None,
        "follow_up_questions": [],
        "language": "en",
        "instructions_found_in_data": False,
        **changes,
    }
    return ModelAnswer(**values)


@dataclass
class FakeProvider:
    answers: list[ModelAnswer | Exception] = field(default_factory=list)
    condensed: Condensed | None = None
    calls: list[tuple[str, str, str]] = field(default_factory=list)
    embeds: int = 0

    async def generate_json(
        self, *, system: str, content: str, schema: type[T], fast: bool = False
    ) -> Generated[T]:
        self.calls.append((schema.__name__, system, content))
        if schema is Condensed:
            assert self.condensed is not None
            return Generated(self.condensed, USAGE)  # type: ignore[arg-type]
        item = self.answers.pop(0)
        if isinstance(item, Exception):
            raise item
        return Generated(item, USAGE)  # type: ignore[arg-type]

    async def embed(
        self, texts: list[str], *, kind: str, titles: list[str] | None = None
    ) -> tuple[list[list[float]], Usage]:
        self.embeds += 1
        return [[0.1] * 4 for _ in texts], USAGE


@dataclass
class FakeStore:
    results: dict[str, list[Match]] = field(default_factory=dict)
    queries: list[tuple[str, Any]] = field(default_factory=list)
    vectors: dict[str, dict[str, Vector]] = field(default_factory=dict)
    fail_delete: bool = False

    async def query(
        self, vector: list[float], *, namespace: str, top_k: int, filter: Any = None
    ) -> list[Match]:
        self.queries.append((namespace, filter))
        return self.results.get(namespace, [])

    async def upsert(self, vectors: Sequence[Vector], *, namespace: str) -> None:
        self.vectors.setdefault(namespace, {}).update({v.id: v for v in vectors})

    async def delete(self, ids: Sequence[str], *, namespace: str) -> None:
        if self.fail_delete:
            from app.ai.client import AiUnavailable

            raise AiUnavailable("fake store down")
        for i in ids:
            self.vectors.get(namespace, {}).pop(i, None)

    async def delete_where(self, filter: Any, *, namespace: str) -> None:
        if self.fail_delete:
            from app.ai.client import AiUnavailable

            raise AiUnavailable("fake store down")
        document_id = filter.get("document_id", {}).get("$eq") if isinstance(filter, dict) else None
        for key, vector in list(self.vectors.get(namespace, {}).items()):
            if vector.metadata.get("document_id") == document_id:
                self.vectors[namespace].pop(key)

    async def dimension(self) -> int:
        return 4


#: Pass as a page's text to make that page an image only (no text layer).
IMAGE_PAGE = "<image page>"


def pdf_bytes(pages: Sequence[str], *, encrypt: bool = False) -> bytes:
    """A minimal valid PDF, one line of Helvetica text per page (``""`` = a blank page)."""
    objects: list[bytes] = []
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, text in enumerate(pages):
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if text == IMAGE_PAGE:  # a page that is only an image (a "scanned" page)
            stream = (
                b"q 200 0 0 200 72 500 cm BI /W 2 /H 2 /CS /G /BPC 8 ID "
                + bytes([0, 255, 255, 0])
                + b" EI Q"
            )
        else:
            stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode() if text else b""
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    encrypt_ref = ""
    if encrypt:
        offsets.append(len(out))
        number = len(objects) + 1
        out += (
            f"{number} 0 obj\n<< /Filter /Standard /V 1 /R 2 /O <{'00' * 32}> /U <{'00' * 32}> "
            f"/P -4 >>\nendobj\n"
        ).encode()
        encrypt_ref = f" /Encrypt {number} 0 R /ID [<{'01' * 16}> <{'01' * 16}>]"
    xref = len(out)
    out += f"xref\n0 {len(offsets) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(offsets) + 1} /Root 1 0 R{encrypt_ref} >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


def scanned_pdf(jpeg: bytes, width: int, height: int, *, text_page: str | None = None) -> bytes:
    """A PDF whose first page is only a JPEG image (no text layer) — a true "scanned" page.

    With ``text_page``, a second page with a text layer follows (a mixed PDF).
    """
    pages = [text_page] if text_page else []
    count = 1 + len(pages)
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        (
            "<< /Type /Pages /Kids ["
            + " ".join(f"{4 + 2 * i} 0 R" for i in range(count))
            + f"] /Count {count} >>"
        ).encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    image_obj = 4 + 2 * count
    draw = f"q 595 0 0 {int(595 * height / width)} 0 400 cm /Im1 Do Q".encode()
    objects.append(
        (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /XObject << /Im1 {image_obj} 0 R >> >> /Contents 5 0 R >>"
        ).encode()
    )
    objects.append(b"<< /Length %d >>\nstream\n" % len(draw) + draw + b"\nendstream")
    for i, text in enumerate(pages, start=1):
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
        objects.append(
            (
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>"
            ).encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    objects.append(
        (
            f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} "
            "/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode "
            f"/Length {len(jpeg)} >>\nstream\n"
        ).encode()
        + jpeg
        + b"\nendstream"
    )
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(offsets) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(offsets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)
