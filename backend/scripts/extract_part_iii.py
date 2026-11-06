"""Extract Part III from the approved Constitution PDF (ADR 0012, A4; REQ-ING-008).

Run from ``backend/`` with the PDF wherever it is kept — it is never committed
(REQ-GIT-015)::

    python -m scripts.extract_part_iii --pdf <path to constitution_of_india.pdf>
    python -m scripts.extract_part_iii --pdf <path> --verify

The first form writes ``data/processed/part_iii_articles.jsonl``, the Learn
module records ``data/processed/learn_modules.jsonl`` (ADR 0013, P4), and their
``part_iii_articles`` and ``learn_modules`` entries of
``data/processed/manifest.json``. ``--verify`` writes nothing: it extracts again
and compares the bytes with the committed files and entries.

Exit status: 0 done (or identical); 1 ``--verify`` found a difference; 2 the
file is not the approved PDF, or its pages are not as the extractor expects —
nothing is written then. Nothing here loads a database or marks anything
verified (A5, OA16).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from scripts.part_iii.pages import ExtractionError
from scripts.part_iii.pdf import SourceMismatchError
from scripts.part_iii.pipeline import (
    LEARN_MANIFEST_KEY,
    LEARN_OUTPUT_NAME,
    MANIFEST_KEY,
    MANIFEST_NAME,
    OUTPUT_NAME,
    extract,
    manifest_bytes,
    serialise,
    serialise_modules,
)
from scripts.part_iii.render import RenderError

DEFAULT_OUT_DIR = Path(__file__).resolve().parents[1] / "data" / "processed"


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--pdf", type=Path, required=True, help="the approved source PDF")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--verify", action="store_true", help="compare, write nothing")
    return parser.parse_args(argv)


def _existing_manifest(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    loaded = json.loads(path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else {}


def _verify(out_dir: Path, outputs: dict[str, tuple[str, bytes, dict[str, object]]]) -> int:
    """Compare each output file and its manifest entry with what is committed."""
    manifest = _existing_manifest(out_dir / MANIFEST_NAME)
    same = True
    for name, (key, jsonl, entry) in outputs.items():
        committed_jsonl = (out_dir / name).read_bytes() if (out_dir / name).exists() else b""
        same_jsonl = committed_jsonl == jsonl
        same_entry = manifest.get(key) == json.loads(json.dumps(entry))
        sys.stdout.write(f"{name}: {'identical' if same_jsonl else 'DIFFERENT'}\n")
        sys.stdout.write(f"{MANIFEST_NAME} [{key}]: {'identical' if same_entry else 'DIFFERENT'}\n")
        same = same and same_jsonl and same_entry
    return 0 if same else 1


def main(argv: Sequence[str] | None = None) -> int:
    args = _arguments(argv)
    try:
        digest, extraction = extract(args.pdf)
    except SourceMismatchError as error:
        sys.stderr.write(f"Refused: not the approved PDF ({error}).\n")
        return 2
    except (ExtractionError, RenderError) as error:
        sys.stderr.write(f"Extraction failed, nothing written: {error}\n")
        return 2
    jsonl, entry = serialise(digest, extraction)
    learn_jsonl, learn_entry = serialise_modules(digest, extraction, jsonl)
    if args.verify:
        return _verify(
            args.out_dir,
            {
                OUTPUT_NAME: (MANIFEST_KEY, jsonl, entry),
                LEARN_OUTPUT_NAME: (LEARN_MANIFEST_KEY, learn_jsonl, learn_entry),
            },
        )
    manifest_path = args.out_dir / MANIFEST_NAME
    manifest = manifest_bytes(
        _existing_manifest(manifest_path), entry, {LEARN_MANIFEST_KEY: learn_entry}
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / OUTPUT_NAME).write_bytes(jsonl)
    (args.out_dir / LEARN_OUTPUT_NAME).write_bytes(learn_jsonl)
    manifest_path.write_bytes(manifest)
    sys.stdout.write(
        f"source sha256 {digest} verified; {len(extraction.records)} records, "
        f"{len(extraction.anomalies)} anomalies listed for review; output sha256 "
        f"{hashlib.sha256(jsonl).hexdigest()}; {len(extraction.modules)} Learn modules, "
        f"output sha256 {hashlib.sha256(learn_jsonl).hexdigest()}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
