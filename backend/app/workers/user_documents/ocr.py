"""Local OCR for scanned pages — owner-approved direction (C4 option O2), ADR 0016/0017.

Runs on this machine only: Poppler's ``pdftoppm`` renders one page to an image and Tesseract
reads it (English, plus Hindi when its model is installed). Nothing leaves the backend. Each page
keeps its original number. A page OCR cannot read (too little text) stays ``scanned`` — reported
as not read, never counted as processed.

Tools are found at ``PDFTOPPM_PATH`` / ``TESSERACT_PATH``, on ``PATH``, or in the default
per-user install folders. Without them, :func:`find_ocr` returns None and the worker keeps the
honest "scanned pages are not read" behaviour. The rendered image is written to a private
temporary directory and deleted immediately; the PDF bytes are never kept on disk afterwards.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

DPI = 200
#: Private model folder (git-ignored) with eng + hin; used when present.
TESSDATA = Path(__file__).resolve().parents[3] / "data" / "tessdata"
PAGE_TIMEOUT_SECONDS = 90

_CANDIDATES = {
    "tesseract": [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe",
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    ],
    "pdftoppm": [],
}


def _tool(name: str) -> str | None:
    configured = os.environ.get(f"{name.upper()}_PATH")
    if configured and Path(configured).exists():
        return configured
    found = shutil.which(name)
    if found:
        return found
    for candidate in _CANDIDATES.get(name, []):
        if candidate.exists():
            return str(candidate)
    if name == "pdftoppm":  # winget Poppler: %LOCALAPPDATA%\Microsoft\WinGet\Packages\...\bin
        root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        for hit in sorted(root.glob("oschwartz10612.Poppler*/**/bin/pdftoppm.exe")):
            return str(hit)
    return None


@dataclass(frozen=True)
class Ocr:
    tesseract: str
    pdftoppm: str
    languages: str
    tessdata: str | None = None

    def _data(self) -> list[str]:
        return ["--tessdata-dir", self.tessdata] if self.tessdata else []

    def page_text(self, pdf: Path, number: int, workdir: Path) -> str:
        prefix = workdir / f"page-{number}"
        render = subprocess.run(  # noqa: S603 — fixed argv, no shell
            [
                self.pdftoppm,
                "-r",
                str(DPI),
                "-f",
                str(number),
                "-l",
                str(number),
                "-png",
                "-singlefile",
                str(pdf),
                str(prefix),
            ],
            capture_output=True,
            timeout=PAGE_TIMEOUT_SECONDS,
            check=False,
        )
        image = prefix.with_suffix(".png")
        if render.returncode != 0 or not image.exists():
            return ""
        try:
            read = subprocess.run(  # noqa: S603 — fixed argv, no shell
                [
                    self.tesseract,
                    *self._data(),
                    str(image),
                    "stdout",
                    "-l",
                    self.languages,
                    "--psm",
                    "3",
                ],
                capture_output=True,
                timeout=PAGE_TIMEOUT_SECONDS,
                check=False,
            )
        finally:
            image.unlink(missing_ok=True)
        if read.returncode != 0:
            return ""
        text = read.stdout.decode("utf-8", "replace")
        return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


def find_ocr() -> Ocr | None:
    tesseract, pdftoppm = _tool("tesseract"), _tool("pdftoppm")
    if not tesseract or not pdftoppm:
        return None
    tessdata = str(TESSDATA) if (TESSDATA / "eng.traineddata").exists() else None
    extra = ["--tessdata-dir", tessdata] if tessdata else []
    listed = subprocess.run(  # noqa: S603 — fixed argv, no shell
        [tesseract, *extra, "--list-langs"], capture_output=True, timeout=30, check=False
    ).stdout.decode("utf-8", "replace")
    available = {line.strip() for line in listed.splitlines()[1:]}
    languages = "+".join(lang for lang in ("eng", "hin") if lang in available) or "eng"
    return Ocr(tesseract, pdftoppm, languages, tessdata)


def ocr_reader(ocr: Ocr, content: bytes) -> Callable[[int], str]:
    """A reader for page numbers of ``content``; call :meth:`close` via the returned object."""
    workdir = Path(tempfile.mkdtemp(prefix="cx-ocr-"))
    pdf = workdir / "document.pdf"
    pdf.write_bytes(content)

    def read(number: int) -> str:
        return ocr.page_text(pdf, number, workdir)

    def close() -> None:
        shutil.rmtree(workdir, ignore_errors=True)

    read.close = close  # type: ignore[attr-defined]
    return read
