"""Add every checked video in videos.json with scripts/video_ingest.py (safe to run again).

    cd backend
    .venv\\Scripts\\python.exe -X utf8 ..\\docs\\operator\\video-batch-2026-11-02\\ingest_batch.py

Held videos (no cues) are skipped and reported. A file already added is reported by the tool
as "already added; nothing added", so a second run creates no duplicates.
"""

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
INPUT = HERE.parent.parent / "local-video-input"
PY = r".venv\Scripts\python.exe"
RUN = [PY, "-I", r"scripts\run_with_demo_env.py", PY, "-m", "scripts.video_ingest"]


def main() -> int:
    batch = json.loads((HERE / "videos.json").read_text(encoding="utf-8"))
    files = [(v, v["file"]) for v in batch["videos"]]
    # The byte-identical browser copy of the 19(1)(a) file, to show re-adding adds nothing.
    first = next(v for v in batch["videos"] if v["slug"] == "article-19-1-a")
    files.append((first, first["file"].replace(".mp4", " (1).mp4")))
    for video, name in files:
        if not video.get("cues"):
            print(f"HELD {video['slug']}: {video['hold']}")
            continue
        caps = HERE / "captions" / f"{video['slug']}.hi.vtt"
        transcript = HERE / "captions" / f"{video['slug']}.transcript.json"
        args = [
            "add", "--file", str(INPUT / name), "--title", video["title"],
            "--description", video["description"], "--topic", video["topic"], "--language", "hi",
            "--articles", video["articles"], "--source-authority", batch["source_authority"],
            "--source-document", batch["source_document"], "--licence-note", batch["licence_note"],
            "--captions", str(caps), "--transcript", str(transcript),
        ]  # fmt: skip
        out = subprocess.run(RUN + args, capture_output=True, text=True, encoding="utf-8")
        print(f"== {video['slug']} ({name[-12:]}): exit {out.returncode}")
        print((out.stdout + out.stderr).strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
