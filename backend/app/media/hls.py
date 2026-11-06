"""HLS transcoding for the video worker — §21 (REQ-VID-003, REQ-VID-036), REQ-COST-008.

One ffmpeg run turns a master file into an HLS package: a master playlist and one media
playlist per rendition, 6-second segments, H.264 + AAC. Two renditions by default (360p and
720p), the minimum REQ-VID-003 asks for; a rendition is never larger than the source. The
package is then checked (:func:`verify_package`): every rendition the master names exists,
has segments, and its total duration matches the source within a second.

Runs only in the worker, never in a request (REQ-VID-036). ffmpeg is found on ``PATH`` or at
``FFMPEG_PATH``; its stderr is kept out of logs except for the exit status.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Rendition:
    name: str
    height: int
    video_kbps: int
    audio_kbps: int = 96


LADDER = (Rendition("360p", 360, 800), Rendition("720p", 720, 2500))
SEGMENT_SECONDS = 6


class TranscodeError(Exception):
    """ffmpeg or ffprobe failed, or the package did not verify."""


def tool(name: str) -> str:
    configured = os.environ.get(f"{name.upper()}_PATH")
    found = configured or shutil.which(name)
    if not found:
        raise TranscodeError(f"{name} is not installed")
    return found


def probe(source: Path) -> tuple[int, float, bool]:
    """(height, duration seconds, has audio) of ``source``."""
    out = subprocess.run(  # noqa: S603 — fixed argv, no shell
        [
            tool("ffprobe"),
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            "-show_format",
            str(source),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if out.returncode != 0:
        raise TranscodeError("ffprobe could not read the source")
    data = json.loads(out.stdout)
    video = next((s for s in data["streams"] if s.get("codec_type") == "video"), None)
    if video is None:
        raise TranscodeError("the source has no video stream")
    audio = any(s.get("codec_type") == "audio" for s in data["streams"])
    return int(video["height"]), float(data["format"]["duration"]), audio


def command(
    source: Path, out_dir: Path, renditions: tuple[Rendition, ...], audio: bool
) -> list[str]:
    argv = [tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-i", str(source)]
    filters = [f"[0:v]split={len(renditions)}" + "".join(f"[v{i}]" for i in range(len(renditions)))]
    filters += [f"[v{i}]scale=-2:{r.height}[v{i}o]" for i, r in enumerate(renditions)]
    argv += ["-filter_complex", ";".join(filters)]
    stream_map = []
    for i, r in enumerate(renditions):
        argv += [
            "-map",
            f"[v{i}o]",
            f"-c:v:{i}",
            "libx264",
            f"-b:v:{i}",
            f"{r.video_kbps}k",
            f"-maxrate:v:{i}",
            f"{int(r.video_kbps * 1.07)}k",
            f"-bufsize:v:{i}",
            f"{r.video_kbps * 2}k",
        ]
        if audio:
            argv += ["-map", "0:a:0", f"-c:a:{i}", "aac", f"-b:a:{i}", f"{r.audio_kbps}k"]
        stream_map.append(f"v:{i},a:{i},name:{r.name}" if audio else f"v:{i},name:{r.name}")
    argv += [
        "-preset",
        "veryfast",
        "-g",
        str(SEGMENT_SECONDS * 30),
        "-sc_threshold",
        "0",
        "-f",
        "hls",
        "-hls_time",
        str(SEGMENT_SECONDS),
        "-hls_playlist_type",
        "vod",
        "-hls_segment_filename",
        (out_dir / "%v" / "seg_%04d.ts").as_posix(),
        "-master_pl_name",
        "master.m3u8",
        "-var_stream_map",
        " ".join(stream_map),
        (out_dir / "%v" / "index.m3u8").as_posix(),
    ]
    return argv


def transcode(
    source: Path, out_dir: Path, ladder: tuple[Rendition, ...] = LADDER
) -> list[Rendition]:
    """Write the HLS package for ``source`` into ``out_dir``; returns the renditions made."""
    height, _, audio = probe(source)
    renditions = tuple(r for r in ladder if r.height <= height) or ladder[:1]
    if len(renditions) < 2:
        raise TranscodeError("the source is too small for two renditions (REQ-VID-003)")
    for r in renditions:
        (out_dir / r.name).mkdir(parents=True, exist_ok=True)
    result = subprocess.run(  # noqa: S603 — fixed argv, no shell
        command(source, out_dir, renditions, audio), capture_output=True, timeout=3600, check=False
    )
    if result.returncode != 0:
        raise TranscodeError(f"ffmpeg exited with status {result.returncode}")
    verify_package(out_dir, renditions, probe(source)[1])
    return list(renditions)


def _duration(playlist: Path) -> tuple[float, int]:
    total, segments = 0.0, 0
    for line in playlist.read_text(encoding="utf-8").splitlines():
        if line.startswith("#EXTINF:"):
            total += float(line[8:].split(",")[0])
            segments += 1
    return total, segments


def verify_package(out_dir: Path, renditions: tuple[Rendition, ...], duration: float) -> None:
    master = (out_dir / "master.m3u8").read_text(encoding="utf-8")
    if master.count("#EXT-X-STREAM-INF") != len(renditions):
        raise TranscodeError("the master playlist does not list every rendition")
    for r in renditions:
        if f"{r.name}/index.m3u8" not in master:
            raise TranscodeError(f"rendition {r.name} is missing from the master playlist")
        total, segments = _duration(out_dir / r.name / "index.m3u8")
        if segments == 0 or abs(total - duration) > 1.0:
            raise TranscodeError(f"rendition {r.name} does not match the source duration")
        if len(list((out_dir / r.name).glob("seg_*.ts"))) != segments:
            raise TranscodeError(f"rendition {r.name} is missing segments")
