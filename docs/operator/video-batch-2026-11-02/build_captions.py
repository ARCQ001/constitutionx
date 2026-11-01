"""Turn checked transcripts into WebVTT captions and transcript JSON (no AI, no network).

    python docs/operator/video-batch-2026-11-02/build_captions.py

Reads ``videos.json`` beside this file. Each video lists its cues (start, end, text) as they
were checked: the timings are the speech segments found by the local Whisper model, and the
text is that model's output with spelling corrected by the checker. The script refuses cues
that overlap, run backwards, are empty, or end after the video does, and writes
``captions/<slug>.hi.vtt`` and ``captions/<slug>.transcript.json``.
"""

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
INPUT = HERE.parent.parent / "local-video-input"


def stamp(seconds: float) -> str:
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{int(h):02}:{int(m):02}:{s:06.3f}"


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return float(out.stdout.strip())


def main() -> int:
    videos = json.loads((HERE / "videos.json").read_text(encoding="utf-8"))["videos"]
    out = HERE / "captions"
    out.mkdir(exist_ok=True)
    problems = 0
    for video in videos:
        cues = video.get("cues") or []
        if not cues:
            print(f"{video['slug']}: held, no checked cues ({video.get('hold', 'no reason given')})")
            continue
        length = duration(INPUT / video["file"])
        last = 0.0
        for start, end, text in cues:
            if not text.strip() or end <= start or start < last - 0.01 or end > length + 0.05:
                print(f"{video['slug']}: bad cue {start}-{end} {text!r} (video {length:.2f}s)")
                problems += 1
            last = end
        lines = ["WEBVTT", "", f"NOTE {video['caption_note']}", ""]
        for i, (start, end, text) in enumerate(cues, 1):
            lines += [str(i), f"{stamp(start)} --> {stamp(end)}", text, ""]
        (out / f"{video['slug']}.hi.vtt").write_text("\n".join(lines), encoding="utf-8")
        (out / f"{video['slug']}.transcript.json").write_text(
            json.dumps([{"start": s, "end": e, "text": t} for s, e, t in cues], ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        print(f"{video['slug']}: {len(cues)} cues, last ends {cues[-1][1]:.2f}s of {length:.2f}s")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
