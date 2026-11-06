"""Register a labelled synthetic test video for the local video flow — §21; development only.

Run from ``backend/`` with the development environment::

    python -m scripts.video_fixture --dry-run
    python -m scripts.video_fixture
    python -m scripts.video_fixture --add-captions   # synthetic English captions + transcript

It renders a 45-second synthetic clip locally with ffmpeg (a test pattern, a running timer,
the words "SYNTHETIC TEST VIDEO" and a tone — no educational content, nothing downloaded),
stores it as the master in media storage, records a ``content_source`` row named as a synthetic
fixture and a ``video`` row (topic ``synthetic-fixture``, ``draft``, ``uploaded``), and queues
the transcode job. It never marks anything verified: the clip is served only in development
with ``MEDIA_DEV_FIXTURES_ENABLED`` and is labelled as test media. Re-running adds nothing if a
fixture already exists.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from sqlalchemy import select

from app.core.config import Environment, get_settings
from app.core.redis import RedisClient
from app.db.models.content import ContentSource
from app.db.models.enums import CaptionFormat, ProcessingStatus, VerificationStatus
from app.db.models.video import Video, VideoCaption, VideoTranscript
from app.db.session import Database
from app.media import hls
from app.media.storage import build_storage
from app.schemas.jsonb.media import RenditionList, TranscriptSegments
from app.services.video_service import FIXTURE_TOPIC
from app.workers import video as video_job
from app.workers.queue import JobQueue

SECONDS = 45
CUE_SECONDS = 9
CUE_TEXT = [
    "Synthetic caption one: this is a generated test video.",
    "Synthetic caption two: it checks captions and the transcript.",
    "Synthetic caption three: nothing here is educational content.",
    "Synthetic caption four: tap a transcript line to seek.",
    "Synthetic caption five: end of the synthetic test video.",
]


def _stamp(seconds: float) -> str:
    whole, millis = int(seconds), int((seconds % 1) * 1000)
    return f"{whole // 3600:02d}:{whole % 3600 // 60:02d}:{whole % 60:02d}.{millis:03d}"


def synthetic_captions(duration: float) -> tuple[str, list[dict[str, object]]]:
    """(WebVTT text, transcript segments) for a synthetic clip; labelled as test media."""
    cues = ["WEBVTT", "", "NOTE Synthetic test captions — not educational content", ""]
    segments: list[dict[str, object]] = []
    for i, text in enumerate(CUE_TEXT):
        start, end = i * CUE_SECONDS, min((i + 1) * CUE_SECONDS, duration)
        if start >= duration:
            break
        cues += [str(i + 1), f"{_stamp(start)} --> {_stamp(end)}", text, ""]
        segments.append(
            {
                "index": i,
                "start_seconds": float(start),
                "end_seconds": float(end),
                "text": text,
                "chunk_id": None,
            }
        )
    return "\n".join(cues), segments


TITLE = "Synthetic test video (fixture)"
FONT = "C\\:/Windows/Fonts/arial.ttf"


def say(line: str) -> None:
    sys.stdout.write(line + "\n")


def render(target: Path) -> None:
    label = (
        f"drawtext=fontfile='{FONT}':text='SYNTHETIC TEST VIDEO':fontsize=56:fontcolor=white:"
        "box=1:boxcolor=black@0.6:x=(w-text_w)/2:y=h*0.12,"
        f"drawtext=fontfile='{FONT}':text='%{{pts\\:hms}}':fontsize=44:fontcolor=yellow:"
        "box=1:boxcolor=black@0.6:x=(w-text_w)/2:y=h*0.78"
    )
    argv = [
        hls.tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=30:duration={SECONDS}",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={SECONDS}",
        "-vf", label, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
        str(target),
    ]  # fmt: skip
    result = subprocess.run(argv, capture_output=True, timeout=300, check=False)  # noqa: S603
    if result.returncode != 0:
        raise SystemExit("ffmpeg could not render the fixture")


async def add_captions() -> int:
    """Give the existing fixture a draft English caption track and transcript (idempotent)."""
    s = get_settings()
    storage = build_storage(s)
    if s.app_env is not Environment.DEVELOPMENT or storage is None:
        sys.stderr.write("refused: development with local media storage only\n")
        return 78
    database = Database(s)
    try:
        async with database.sessions() as session:
            video = await session.scalar(select(Video).where(Video.topic == FIXTURE_TOPIC))
            if video is None:
                say("no synthetic fixture; run without --add-captions first")
                return 1
            exists_ = await session.scalar(
                select(VideoCaption.id).where(VideoCaption.video_id == video.id)
            )
            if exists_:
                say("the fixture already has captions; nothing added")
                return 0
            vtt, segments = synthetic_captions(video.duration_seconds)
            key = f"{video_job.package_prefix(video)}/captions/en.vtt"
            with tempfile.TemporaryDirectory(prefix="cx-captions-") as tmp:
                path = Path(tmp) / "en.vtt"
                path.write_text(vtt, encoding="utf-8")
                storage.put_file(key, path)
            session.add(
                VideoCaption(
                    video_id=video.id,
                    language="en",
                    format=CaptionFormat.VTT,
                    storage_key=key,
                    is_auto_generated=False,
                    verification_status=VerificationStatus.DRAFT,
                )
            )
            session.add(
                VideoTranscript(
                    video_id=video.id,
                    language="en",
                    storage_key=None,
                    segments=TranscriptSegments.model_validate({"segments": segments}),
                    is_auto_generated=False,
                    verification_status=VerificationStatus.DRAFT,
                )
            )
            video.has_captions = True
            await session.commit()
            say(f"added {len(segments)} synthetic cues and transcript segments (draft)")
            return 0
    finally:
        await database.dispose()


async def main(dry_run: bool) -> int:
    s = get_settings()
    if s.app_env is not Environment.DEVELOPMENT:
        sys.stderr.write("refused: development only\n")
        return 78
    storage = build_storage(s)
    if storage is None:
        sys.stderr.write("refused: MEDIA_STORAGE_PROVIDER=local and MEDIA_LOCAL_ROOT needed\n")
        return 78
    database = Database(s)
    try:
        async with database.sessions() as session:
            existing = await session.scalar(select(Video.id).where(Video.topic == FIXTURE_TOPIC))
        if existing:
            say("a synthetic fixture already exists; nothing added")
            return 0
        video_id = uuid.uuid4()
        master_key = f"masters/{video_id}/v1/source.mp4"
        prefix = f"videos/{video_id}/v1"
        say(f"plan: render {SECONDS}s synthetic clip; master {master_key}; package {prefix}/")
        if dry_run:
            say("dry run: nothing rendered, stored or recorded")
            return 0
        with tempfile.TemporaryDirectory(prefix="cx-fixture-") as tmp:
            clip = Path(tmp) / "source.mp4"
            render(clip)
            height, duration, audio = hls.probe(clip)
            digest = hashlib.sha256(clip.read_bytes()).hexdigest()
            size = clip.stat().st_size
            storage.put_file(master_key, clip)
        async with database.sessions() as session:
            source = ContentSource(
                authority="ConstitutionX synthetic test fixture (not a legal source)",
                document="Synthetic test video",
                version="fixture-1",
                licence_note="Generated locally by scripts/video_fixture.py; test media only.",
            )
            session.add(source)
            await session.flush()
            session.add(
                Video(
                    id=video_id,
                    title=TITLE,
                    description="A generated test pattern used to check upload, transcoding, "
                    "playback, seeking and resume. Not educational content.",
                    topic=FIXTURE_TOPIC,
                    storage_provider=storage.provider,
                    storage_key=master_key,
                    hls_manifest_key=f"{prefix}/master.m3u8",
                    thumbnail_key=f"{prefix}/poster.jpg",
                    duration_seconds=max(1, round(duration)),
                    renditions=RenditionList(renditions=[]),
                    aspect_ratio="16:9",
                    size_bytes=size,
                    checksum=digest,
                    default_language="en",
                    has_captions=False,
                    version="v1",
                    source_id=source.id,
                    processing_status=ProcessingStatus.UPLOADED,
                    verification_status=VerificationStatus.DRAFT,
                )
            )
            await session.commit()
        redis = RedisClient(s)
        try:
            await JobQueue(redis).enqueue(video_job.KIND, video_id=str(video_id))
        finally:
            await redis.close()
        say(f"recorded and queued: {height}p, {duration:.1f}s, audio {audio}, {size} bytes")
        return 0
    finally:
        await database.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--add-captions", action="store_true")
    args = parser.parse_args()
    if args.add_captions:
        raise SystemExit(asyncio.run(add_captions()))
    raise SystemExit(asyncio.run(main(args.dry_run)))
