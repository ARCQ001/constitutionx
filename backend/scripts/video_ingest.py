"""Add your own video to ConstitutionX — an operator tool that needs no AI and no coding assistant.

Run from ``backend/`` with the demo environment (the worker and media server must be running;
``start-demo.ps1`` starts both)::

    python -I scripts/run_with_demo_env.py .venv/Scripts/python.exe -m scripts.video_ingest add \\
        --file D:/videos/article21.mp4 --title "Article 21 explained" \\
        --description "..." --topic fundamental-rights --language en --articles 21,21A \\
        --source-authority "Your name or organisation" --source-document "Own recording" \\
        --licence-note "Recorded by the owner; all rights held" \\
        --captions D:/videos/article21.en.vtt [--transcript D:/videos/article21.json] [--dry-run]
    ... -m scripts.video_ingest status [--id <video id>]
    ... -m scripts.video_ingest retry --id <video id>
    ... -m scripts.video_ingest poster --id <video id> --file D:/videos/poster.jpg
    ... -m scripts.video_ingest publish --id <video id> --reviewer <your app email> --confirm

``add`` checks everything before writing: the file plays (ffprobe), the title, topic and language,
that every Article named is published in Learn, and that the captions are valid WebVTT within the
video's length. It stores the master in local media storage, records where the video came from
(a ``content_source`` row), links the Articles (``video explains article``), stores the captions
and the transcript as drafts, and queues the transcode job for the worker (ffmpeg, local, no AI).
The same file added twice (same SHA-256) adds nothing. The transcript is the caption cues unless
``--transcript`` gives a JSON list of ``{"start": s, "end": s, "text": "..."}``.

``status`` shows each video's processing and publication state. ``retry`` queues a failed
transcode again (the worker removes any partial package first; a ready video is never touched).
``poster`` stores your image beside the package and points the video at it.

``publish`` is the owner's act: it needs a processed (``ready``) video with captions and a
transcript in its language, and an active app account as the reviewer. It marks the video, its
captions and its transcript verified and records ``submitted`` and ``approved`` in
``content_review``. Only then is the video served (REQ-VID-003/004). With
``--standing-authorization`` the reviewer is the agent's own account (never the owner's) and the
review notes say the video was agent-checked and not reviewed personally by the owner.
Synthetic fixtures are refused. Development (local) only.
Exit status: 0 done; 1 refused or a problem.
"""

# ruff: noqa: ASYNC240 — a single-user operator command; it reads the operator's own local files
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from app.core.config import Environment, get_settings
from app.core.redis import RedisClient
from app.db.models.content import Article, ContentRelation, ContentReview, ContentSource
from app.db.models.enums import (
    CaptionFormat,
    ContentType,
    ProcessingStatus,
    RelationType,
    ReviewAction,
    UserStatus,
    VerificationStatus,
)
from app.db.models.identity import User
from app.db.models.video import Video, VideoCaption, VideoTranscript
from app.db.session import Database
from app.media import hls
from app.media.storage import build_storage
from app.schemas.jsonb.media import RenditionList, TranscriptSegments
from app.services.video_service import FIXTURE_TOPIC
from app.workers import video as video_job
from app.workers.queue import JobQueue

VIDEO_TYPES = {".mp4", ".mov", ".mkv", ".m4v", ".webm"}
LANGUAGES = {"en", "hi"}
#: The owner's account is never named for agent-checked publication (owner-decisions.md).
OWNER_EMAIL = "yadavarcq@gmail.com"
AGENT_NOTES = (
    "Agent-checked with scripts/video_ingest.py publish --standing-authorization: playback, "
    "captions and transcript checked by the coding agent; published under the owner's standing "
    "authorization of 2026-11-01 (owner-decisions.md). Not reviewed personally by the owner."
)
TOPIC = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
STAMP = re.compile(r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})")


class Refused(Exception):
    pass


def say(line: str) -> None:
    sys.stdout.write(line + "\n")


def _seconds(stamp: str) -> float:
    m = STAMP.fullmatch(stamp.strip())
    if not m:
        raise Refused(f"not a WebVTT timestamp: {stamp!r}")
    h, mi, s, ms = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mi * 60 + s + ms / 1000


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def parse_vtt(text: str) -> list[Cue]:
    """The cues of a WebVTT file, or ``Refused`` naming the problem."""
    lines = text.replace("\r\n", "\n").lstrip("\ufeff").split("\n")
    if not lines or not lines[0].startswith("WEBVTT"):
        raise Refused(
            "the captions file must start with WEBVTT (convert SRT with: ffmpeg -i in.srt out.vtt)"
        )
    cues: list[Cue] = []
    i = 1
    while i < len(lines):
        if "-->" in lines[i]:
            left, right = lines[i].split("-->", 1)
            start, end = _seconds(left), _seconds(right.split()[0])
            body: list[str] = []
            i += 1
            while i < len(lines) and lines[i].strip():
                body.append(lines[i].strip())
                i += 1
            if end <= start or not body:
                raise Refused(f"caption cue at {left.strip()} is empty or ends before it starts")
            cues.append(Cue(start, end, " ".join(body)))
        i += 1
    if not cues:
        raise Refused("the captions file has no cues")
    return cues


def transcript_segments(cues: list[Cue], path: Path | None) -> list[dict[str, object]]:
    items = (
        [
            Cue(float(x["start"]), float(x["end"]), str(x["text"]).strip())
            for x in json.loads(path.read_text(encoding="utf-8"))
        ]
        if path
        else cues
    )
    if not items or any(not c.text or c.end <= c.start for c in items):
        raise Refused("every transcript segment needs text and an end after its start")
    return [
        {
            "index": i,
            "start_seconds": c.start,
            "end_seconds": c.end,
            "text": c.text,
            "chunk_id": None,
        }
        for i, c in enumerate(items)
    ]


async def _articles(session, numbers: list[str]) -> list[Article]:  # type: ignore[no-untyped-def]
    found = {
        a.number: a
        for a in (
            await session.execute(select(Article).where(Article.number.in_(numbers)))
        ).scalars()
        if a.verification_status == VerificationStatus.VERIFIED
    }
    if missing := [n for n in numbers if n not in found]:
        raise Refused(f"not published in Learn: Article {', '.join(missing)}")
    return [found[n] for n in numbers]


async def _source(session, args: argparse.Namespace) -> ContentSource:  # type: ignore[no-untyped-def]
    """One source row per (document, version): videos from the same source share it."""
    source = await session.scalar(
        select(ContentSource).where(
            ContentSource.document == args.source_document, ContentSource.version == "1"
        )
    )
    if source is None:
        source = ContentSource(
            authority=args.source_authority,
            document=args.source_document,
            version="1",
            licence_note=args.licence_note,
        )
        session.add(source)
        await session.flush()
    return source  # type: ignore[no-any-return]


def _checked_inputs(args: argparse.Namespace) -> Path:
    """The video file, once the file, title, topic and language pass their checks."""
    source_file = Path(args.file)
    if not source_file.is_file() or source_file.suffix.lower() not in VIDEO_TYPES:
        raise Refused(f"the video file must exist and be one of {sorted(VIDEO_TYPES)}")
    if not args.title.strip():
        raise Refused("--title is empty")
    if not TOPIC.fullmatch(args.topic) or args.topic == FIXTURE_TOPIC:
        raise Refused("--topic must be lower-case words joined by hyphens, e.g. fundamental-rights")
    if args.language not in LANGUAGES:
        raise Refused(f"--language must be one of {sorted(LANGUAGES)}")
    return source_file


async def add(args: argparse.Namespace, database: Database, storage) -> int:  # type: ignore[no-untyped-def]
    source_file = _checked_inputs(args)
    try:
        height, duration, _audio = hls.probe(source_file)
    except Exception as error:  # noqa: BLE001 — ffprobe failure, reported plainly
        raise Refused(f"ffprobe could not read the video ({error})") from None
    cues = parse_vtt(Path(args.captions).read_text(encoding="utf-8"))
    if cues[-1].end > duration + 1:
        raise Refused(f"captions run to {cues[-1].end:.0f}s but the video is {duration:.0f}s long")
    segments = transcript_segments(cues, Path(args.transcript) if args.transcript else None)
    numbers = [n.strip() for n in args.articles.split(",") if n.strip()]
    digest = hashlib.sha256(source_file.read_bytes()).hexdigest()
    async with database.sessions() as session:
        existing = await session.scalar(
            select(Video.id).where(Video.checksum == digest, Video.superseded_by_id.is_(None))
        )
        if existing:
            say(f"this file is already added as video {existing}; nothing added")
            return 0
        articles = await _articles(session, numbers)
    video_id = uuid.uuid4()
    master_key = f"masters/{video_id}/v1/source{source_file.suffix.lower()}"
    prefix = f"videos/{video_id}/v1"
    say(
        f"checked: {duration:.0f}s, {height}p, {len(cues)} caption cues, "
        f"{len(segments)} transcript segments, Articles {', '.join(numbers)}"
    )
    say(f"plan: master {master_key}; package {prefix}/; video {video_id}")
    if args.dry_run:
        say("dry run: nothing stored, recorded or queued")
        return 0
    storage.put_file(master_key, source_file)
    caption_key = f"masters/{video_id}/v1/captions/{args.language}.vtt"
    storage.put_file(caption_key, Path(args.captions))
    try:
        async with database.sessions() as session:
            source = await _source(session, args)
            session.add(
                Video(
                    id=video_id,
                    title=args.title.strip(),
                    description=args.description.strip() or None,
                    topic=args.topic,
                    storage_provider=storage.provider,
                    storage_key=master_key,
                    hls_manifest_key=f"{prefix}/master.m3u8",
                    thumbnail_key=f"{prefix}/poster.jpg",
                    duration_seconds=max(1, round(duration)),
                    renditions=RenditionList(renditions=[]),
                    aspect_ratio=None,
                    size_bytes=source_file.stat().st_size,
                    checksum=digest,
                    default_language=args.language,
                    has_captions=True,
                    version="v1",
                    source_id=source.id,
                    processing_status=ProcessingStatus.UPLOADED,
                    verification_status=VerificationStatus.DRAFT,
                )
            )
            await session.flush()
            session.add(
                VideoCaption(
                    video_id=video_id,
                    language=args.language,
                    format=CaptionFormat.VTT,
                    storage_key=caption_key,
                    is_auto_generated=False,
                    verification_status=VerificationStatus.DRAFT,
                )
            )
            session.add(
                VideoTranscript(
                    video_id=video_id,
                    language=args.language,
                    storage_key=None,
                    segments=TranscriptSegments.model_validate({"segments": segments}),
                    is_auto_generated=False,
                    verification_status=VerificationStatus.DRAFT,
                )
            )
            for article in articles:
                session.add(
                    ContentRelation(
                        from_type=ContentType.VIDEO,
                        from_id=video_id,
                        to_type=ContentType.ARTICLE,
                        to_id=article.id,
                        relation_type=RelationType.EXPLAINS,
                    )
                )
            await session.commit()
    except Exception:
        # Nothing was recorded: remove the stored master and captions so no orphan stays.
        storage.delete_prefix(f"masters/{video_id}/")
        raise
    await _enqueue(video_id)
    say(f"added video {video_id} (draft); transcoding queued. Check with: status --id {video_id}")
    return 0


async def _enqueue(video_id: uuid.UUID) -> None:
    redis = RedisClient(get_settings())
    try:
        await JobQueue(redis).enqueue(video_job.KIND, video_id=str(video_id))
    finally:
        await redis.close()


async def _video(session, raw: str) -> Video:  # type: ignore[no-untyped-def]
    try:
        video = await session.get(Video, uuid.UUID(raw))
    except ValueError:
        video = None
    if not isinstance(video, Video):
        raise Refused(f"no video {raw}")
    return video


async def status(args: argparse.Namespace, database: Database) -> int:
    async with database.sessions() as session:
        query = select(Video).order_by(Video.created_at.desc())
        if args.id:
            query = query.where(Video.id == uuid.UUID(args.id))
        for v in (await session.execute(query)).scalars():
            caps = (
                (await session.execute(select(VideoCaption).where(VideoCaption.video_id == v.id)))
                .scalars()
                .all()
            )
            trs = (
                (
                    await session.execute(
                        select(VideoTranscript).where(VideoTranscript.video_id == v.id)
                    )
                )
                .scalars()
                .all()
            )
            served = (
                v.processing_status is ProcessingStatus.READY
                and v.verification_status is VerificationStatus.VERIFIED
                and any(c.verification_status is VerificationStatus.VERIFIED for c in caps)
                and any(t.verification_status is VerificationStatus.VERIFIED for t in trs)
            )
            say(
                f"{v.id} | {v.title} | topic {v.topic} | processing {v.processing_status.value} | "
                f"{v.verification_status.value} | captions {len(caps)} | transcripts {len(trs)} | "
                f"{'SERVED' if served else 'not served'}"
            )
    return 0


async def retry(args: argparse.Namespace, database: Database) -> int:
    async with database.sessions() as session:
        video = await _video(session, args.id)
        if video.processing_status is ProcessingStatus.READY:
            say("the video is ready: nothing to retry")
            return 0
        if video.processing_status is ProcessingStatus.PROCESSING:
            say(
                "the worker is processing it (a stuck job is reclaimed automatically); "
                "not queued again"
            )
            return 0
        video.processing_status = ProcessingStatus.UPLOADED
        await session.commit()
    await _enqueue(video.id)
    say(f"queued {video.id} again")
    return 0


async def poster(args: argparse.Namespace, database: Database, storage) -> int:  # type: ignore[no-untyped-def]
    image = Path(args.file)
    if not image.is_file() or image.suffix.lower() not in {".jpg", ".jpeg"}:
        raise Refused("the poster must be a .jpg file")
    async with database.sessions() as session:
        video = await _video(session, args.id)
        if video.processing_status is not ProcessingStatus.READY:
            raise Refused("wait until the video is ready (status), then add the poster")
        key = f"{video_job.package_prefix(video)}/poster-custom.jpg"
        storage.put_file(key, image)
        video.thumbnail_key = key
        await session.commit()
    say(f"poster stored at {key}")
    return 0


async def _publishable(session, args: argparse.Namespace) -> tuple[Video, User]:  # type: ignore[no-untyped-def]
    if args.standing_authorization and args.reviewer == OWNER_EMAIL:
        raise Refused("agent-checked publication names the agent's account, not the owner")
    video = await _video(session, args.id)
    if video.topic == FIXTURE_TOPIC:
        raise Refused("a synthetic fixture is never published")
    if video.processing_status is not ProcessingStatus.READY:
        raise Refused(f"the video is {video.processing_status.value}, not ready")
    reviewer = await session.scalar(select(User).where(User.email == args.reviewer))
    if reviewer is None or reviewer.status != UserStatus.ACTIVE:
        raise Refused("--reviewer must be an active app account")
    return video, reviewer


async def publish(args: argparse.Namespace, database: Database) -> int:
    if not args.confirm:
        raise Refused(
            "publishing is the owner's act: add --confirm after checking the video, "
            "captions and transcript"
        )
    async with database.sessions() as session:
        video, reviewer = await _publishable(session, args)
        lang = video.default_language
        caps = [
            c
            for c in (
                await session.execute(select(VideoCaption).where(VideoCaption.video_id == video.id))
            ).scalars()
            if c.language == lang
        ]
        trs = [
            t
            for t in (
                await session.execute(
                    select(VideoTranscript).where(VideoTranscript.video_id == video.id)
                )
            ).scalars()
            if t.language == lang
        ]
        if not caps or not trs:
            raise Refused(f"captions and a transcript in '{lang}' are required before publishing")
        if video.verification_status is VerificationStatus.VERIFIED:
            say("already published; nothing changed")
            return 0
        now = datetime.now(UTC)
        notes = (
            AGENT_NOTES if args.standing_authorization
            else "Published by the owner with scripts/video_ingest.py publish"
        )  # fmt: skip
        targets: list[tuple[ContentType, Video | VideoCaption | VideoTranscript]] = [
            (ContentType.VIDEO, video),
            *((ContentType.VIDEO_CAPTION, c) for c in caps),
            *((ContentType.VIDEO_TRANSCRIPT, t) for t in trs),
        ]
        for kind, row in targets:
            row.verification_status = VerificationStatus.VERIFIED
            if hasattr(row, "reviewer_id"):
                row.reviewer_id = reviewer.id
            if hasattr(row, "reviewed_at"):
                row.reviewed_at = now
            for step in (ReviewAction.SUBMITTED, ReviewAction.APPROVED):
                session.add(
                    ContentReview(
                        content_type=kind,
                        content_id=row.id,
                        reviewer_id=reviewer.id,
                        action=step,
                        notes=notes,
                    )
                )
        await session.commit()
    say(
        f"published {args.id}: video, {len(caps)} caption track(s) and "
        f"{len(trs)} transcript(s) verified"
    )
    return 0


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    a = sub.add_parser("add")
    for name in (
        "--file",
        "--title",
        "--topic",
        "--articles",
        "--captions",
        "--source-authority",
        "--source-document",
        "--licence-note",
    ):
        a.add_argument(name, required=True)
    a.add_argument("--description", default="")
    a.add_argument("--language", default="en")
    a.add_argument("--transcript")
    a.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("status")
    s.add_argument("--id")
    r = sub.add_parser("retry")
    r.add_argument("--id", required=True)
    p = sub.add_parser("poster")
    p.add_argument("--id", required=True)
    p.add_argument("--file", required=True)
    pub = sub.add_parser("publish")
    pub.add_argument("--id", required=True)
    pub.add_argument("--reviewer", required=True)
    pub.add_argument("--confirm", action="store_true")
    pub.add_argument(
        "--standing-authorization",
        action="store_true",
        help="agent-checked publication under the owner's 1 Nov 2026 authorization",
    )
    return parser.parse_args(argv)


async def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    storage = build_storage(settings)
    if settings.app_env is not Environment.DEVELOPMENT or storage is None:
        raise Refused(
            "development with MEDIA_STORAGE_PROVIDER=local only (use run_with_demo_env.py)"
        )
    database = Database(settings)
    try:
        if args.command == "add":
            return await add(args, database, storage)
        if args.command == "status":
            return await status(args, database)
        if args.command == "retry":
            return await retry(args, database)
        if args.command == "poster":
            return await poster(args, database, storage)
        return await publish(args, database)
    finally:
        await database.dispose()


def main(argv: list[str] | None = None) -> int:
    # Titles may be in Hindi; a Windows console's default code page cannot print them.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = _arguments(argv)
    try:
        return asyncio.run(run(args))
    except (Refused, OSError, ValueError) as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
