"""Local, free transcription of the videos in a folder with faster-whisper (no AI service).

    python transcribe.py <video-folder> <output-folder> [small|medium] ["name part|other part"]

Writes one JSON per video: the detected language, and each speech segment with its timing,
text and the model's confidence. The output is a draft: read it, correct it, then build captions.
The "(1).mp4" copies a browser makes of a repeated download are skipped.
"""

import json
import pathlib
import subprocess
import sys

import numpy as np
from faster_whisper import WhisperModel

src, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
model = WhisperModel(sys.argv[3] if len(sys.argv) > 3 else "small", device="cpu", compute_type="int8")
for f in sorted(src.glob("*.mp4")):
    if f.name.endswith("(1).mp4"):
        continue
    if len(sys.argv) > 4 and not any(k in f.name for k in sys.argv[4].split("|")):
        continue
    pcm = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(f), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
        capture_output=True, check=True,
    ).stdout
    audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
    segs, info = model.transcribe(
        audio, beam_size=5, vad_filter=True, condition_on_previous_text=False, language="hi"
    )
    segs = [
        {"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
         "avg_logprob": round(s.avg_logprob, 3), "no_speech": round(s.no_speech_prob, 3)}
        for s in segs
    ]
    stem = f.name.split(" Made")[0].split(" Al Cartoon")[0].split("  ")[0][:60]
    (out / f"{stem}.{sys.argv[3]}.json").write_text(
        json.dumps({"file": f.name, "language": info.language, "lang_prob": round(info.language_probability, 3),
                    "duration": info.duration, "segments": segs}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    print(f.name[:50], info.language, round(info.language_probability, 2), len(segs), flush=True)
