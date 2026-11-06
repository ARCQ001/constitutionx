"""The local video flow end to end — §20.1, §21; REQ-VID-004, REQ-VID-012–015, REQ-VID-031–037.

Master in local storage → worker transcodes with real ffmpeg → verified HLS package with two
renditions and a poster → listed → signed playback URL accepted by the CDN stand-in's token
check (and refused when tampered, expired or outside its directory) → watch progress with
resume, seek and completion rules. On the guarded test database and Redis database 15.
"""

from __future__ import annotations

import asyncio
import subprocess
import time
import urllib.parse
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import delete, insert, select, update

from app.db.models.content import ContentSource
from app.db.models.enums import CaptionFormat, ProcessingStatus, VerificationStatus
from app.db.models.video import Video, VideoCaption, VideoTranscript
from app.media import hls
from app.media.storage import LocalStorage
from app.workers import lease as lease_module
from app.workers.video import VideoProcessor
from scripts.local_media_server import authorise
from scripts.video_fixture import synthetic_captions
from tests.articles.conftest import auth
from tests.auth.conftest import SignedIn, execute, sign_in
from tests.video.conftest import SIGNING_KEY


def _ffmpeg() -> bool:
    try:
        hls.tool("ffmpeg")
        hls.tool("ffprobe")
    except hls.TranscodeError:
        return False
    return True


pytestmark = [
    pytest.mark.usefixtures("clean"),
    pytest.mark.skipif(not _ffmpeg(), reason="ffmpeg is a worker dependency, not installed here"),
]
BASE = "/api/v1/videos"
SECONDS = 36


def clip(target: Path, seconds: int = SECONDS) -> None:
    subprocess.run(  # noqa: S603 — fixed argv
        [
            hls.tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=30:duration={seconds}",
            "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", str(target),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )  # fmt: skip


async def register(
    database: SecretStr, storage: LocalStorage, master: Path, *, topic: str = "synthetic-fixture"
) -> uuid.UUID:
    rows = await execute(
        database,
        insert(ContentSource)
        .values(
            authority="Synthetic test fixture",
            document="Synthetic test video",
            version="fixture-1",
            licence_note="Generated in tests.",
        )
        .returning(ContentSource.id),
    )
    video_id = uuid.uuid4()
    prefix = f"videos/{video_id}/v1"
    storage.put_file(f"masters/{video_id}/v1/source.mp4", master)
    await execute(
        database,
        insert(Video).values(
            id=video_id,
            title="Synthetic test video",
            topic=topic,
            storage_provider="local",
            storage_key=f"masters/{video_id}/v1/source.mp4",
            hls_manifest_key=f"{prefix}/master.m3u8",
            thumbnail_key=f"{prefix}/poster.jpg",
            duration_seconds=SECONDS,
            renditions={"renditions": []},
            default_language="en",
            version="v1",
            source_id=rows[0]["id"],
            processing_status=ProcessingStatus.UPLOADED,
            verification_status=VerificationStatus.DRAFT,
        ),
    )
    return video_id


def worker(app: FastAPI, storage: LocalStorage) -> VideoProcessor:
    return VideoProcessor(app.state.database.sessions, app.state.job_queue, storage)


T0 = datetime.now(UTC) - timedelta(minutes=10)


async def report(
    client: AsyncClient,
    user: SignedIn,
    video_id: uuid.UUID,
    position: int,
    delta: int,
    at: float | datetime,
    key: str | None = None,
) -> Response:
    """One report created ``at`` seconds after ``T0`` (or at a given time)."""
    sent = at if isinstance(at, datetime) else T0 + timedelta(seconds=at)
    return await client.put(
        f"{BASE}/{video_id}/progress",
        json={
            "position_seconds": position,
            "watched_delta_seconds": delta,
            "sent_at": sent.isoformat(),
        },
        headers={**auth(user), "Idempotency-Key": key or f"key-{uuid.uuid4().hex[:16]}"},
    )


def path_of(url: str) -> str:
    return url.removeprefix("http://127.0.0.1:8002")


async def test_upload_transcode_list_play_seek_and_resume(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    database: SecretStr,
    storage: LocalStorage,
    media_root: Path,
    tmp_path: Path,
) -> None:
    clip(tmp_path / "source.mp4")
    video_id = await register(database, storage, tmp_path / "source.mp4")

    # Not ready: not listed, no playback.
    assert (await client.get(BASE, headers=auth(reader))).json()["data"] == []
    early = await client.post(f"{BASE}/{video_id}/playback", headers=auth(reader))
    assert early.status_code == 404

    assert await worker(app, storage).process(video_id) == ProcessingStatus.READY
    files = storage.list_prefix(f"videos/{video_id}/v1")
    assert f"videos/{video_id}/v1/master.m3u8" in files
    assert f"videos/{video_id}/v1/poster.jpg" in files
    assert any(f.endswith("360p/index.m3u8") for f in files)
    assert any(f.endswith("720p/index.m3u8") for f in files)

    listed = (await client.get(BASE, headers=auth(reader))).json()["data"]
    assert len(listed) == 1
    item = listed[0]
    assert item["renditions"] == ["360p", "720p"]
    assert item["label"].startswith("Synthetic test video")
    assert item["progress"] is None
    root = media_root.resolve()  # noqa: ASYNC240 — test setup
    assert authorise(path_of(item["thumbnail_url"]), SIGNING_KEY, root) is not None

    played = await client.post(f"{BASE}/{video_id}/playback", headers=auth(reader))
    assert played.status_code == 200
    playback = played.json()["data"]
    assert playback["resume_position_seconds"] == 0 and playback["offer_resume"] is False
    url = path_of(playback["manifest_url"])
    master = authorise(url, SIGNING_KEY, root)
    assert master is not None and master.name == "master.m3u8"
    # A player resolves renditions and segments relative to the playlist: same token.
    assert authorise(url.replace("master.m3u8", "360p/index.m3u8"), SIGNING_KEY, root)
    assert authorise(url.replace("master.m3u8", "720p/seg_0000.ts"), SIGNING_KEY, root)
    # Refused: tampered token, another directory, expired.
    assert authorise(url.replace("HS256-", "HS256-x"), SIGNING_KEY, root) is None
    other = url.replace(f"/videos/{video_id}/v1/", f"/masters/{video_id}/v1/")
    assert authorise(other.replace("master.m3u8", "source.mp4"), SIGNING_KEY, root) is None
    expired_at = int(urllib.parse.parse_qs(url.split("/")[1])["expires"][0]) + 1
    assert authorise(url, SIGNING_KEY, root, now=expired_at) is None

    # Seek forward without watching: position and max move, nothing is completed.
    seek = (await report(client, reader, video_id, 34, 0, at=0)).json()["data"]
    assert seek == {
        "position_seconds": 34,
        "watched_seconds": 0,
        "max_position_seconds": 34,
        "completed": False,
    }
    back = (await report(client, reader, video_id, 31, 2, at=2, key="seek-back-001")).json()
    back = back["data"]
    assert back["max_position_seconds"] == 34 and back["position_seconds"] == 31
    # Resume is offered past 30 s.
    resume = (await client.post(f"{BASE}/{video_id}/playback", headers=auth(reader))).json()
    assert resume["data"]["resume_position_seconds"] == 31
    assert resume["data"]["offer_resume"] is True

    # A retry of the same report, at any later time (no cache involved), applies nothing.
    once = (await report(client, reader, video_id, 31, 2, at=2, key="seek-back-001")).json()
    assert once["data"] == back
    # A burst cannot claim more watched time than the time between its reports (+3 s slack).
    burst = (await report(client, reader, video_id, 33, 30, at=3)).json()["data"]
    assert burst["watched_seconds"] - back["watched_seconds"] == 4
    newer = (await report(client, reader, video_id, 20, 10, at=20)).json()["data"]
    assert newer["position_seconds"] == 20
    # An older report arriving late (overtaken, or replayed after any dedupe window) is stale:
    # it cannot move the position back to 35 or add its watched time.
    late = (await report(client, reader, video_id, 35, 5, at=10)).json()["data"]
    assert late == newer
    # Too old to order safely: treated as a replay, nothing applied.
    old = await report(client, reader, video_id, 1, 0, at=datetime.now(UTC) - timedelta(hours=25))
    assert old.status_code == 200 and old.json()["data"] == newer

    # Played through: completion follows accumulated watched time (90 % of 36 s).
    done = (await report(client, reader, video_id, 36, 40, at=120)).json()["data"]
    assert done["completed"] is True and done["watched_seconds"] == SECONDS
    after = (await client.post(f"{BASE}/{video_id}/playback", headers=auth(reader))).json()
    assert after["data"]["resume_position_seconds"] == 0  # completed: start from the beginning


async def test_a_broken_master_ends_failed_and_leaves_no_package(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    database: SecretStr,
    storage: LocalStorage,
    tmp_path: Path,
) -> None:
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video at all")
    video_id = await register(database, storage, broken)

    assert await worker(app, storage).process(video_id) == ProcessingStatus.FAILED
    assert storage.list_prefix(f"videos/{video_id}/v1") == []
    assert (await client.get(BASE, headers=auth(reader))).json()["data"] == []


async def test_unreviewed_non_fixture_videos_are_never_served(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    database: SecretStr,
    storage: LocalStorage,
    tmp_path: Path,
) -> None:
    clip(tmp_path / "source.mp4", seconds=8)
    video_id = await register(database, storage, tmp_path / "source.mp4", topic="article-21")
    await execute(
        database,
        update(Video).values(processing_status=ProcessingStatus.READY),
    )
    assert (await client.get(BASE, headers=auth(reader))).json()["data"] == []
    assert (await client.get(f"{BASE}/{video_id}", headers=auth(reader))).status_code == 404


async def add_tracks(
    database: SecretStr,
    storage: LocalStorage,
    video_id: uuid.UUID,
    tmp_path: Path,
    status: VerificationStatus,
) -> None:
    vtt, segments = synthetic_captions(SECONDS)
    path = tmp_path / f"en-{status.value}.vtt"
    path.write_text(vtt, encoding="utf-8")
    key = f"videos/{video_id}/v1/captions/en-{status.value}.vtt"
    storage.put_file(key, path)
    await execute(database, delete(VideoCaption).where(VideoCaption.video_id == video_id))
    await execute(database, delete(VideoTranscript).where(VideoTranscript.video_id == video_id))
    await execute(
        database,
        insert(VideoCaption).values(
            video_id=video_id,
            language="en",
            format=CaptionFormat.VTT,
            storage_key=key,
            is_auto_generated=False,
            verification_status=status,
        ),
    )
    await execute(
        database,
        insert(VideoTranscript).values(
            video_id=video_id,
            language="en",
            segments={"segments": segments},
            is_auto_generated=False,
            verification_status=status,
        ),
    )


async def test_captions_and_transcript_for_the_fixture(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    database: SecretStr,
    storage: LocalStorage,
    media_root: Path,
    tmp_path: Path,
) -> None:
    clip(tmp_path / "source.mp4", seconds=12)
    video_id = await register(database, storage, tmp_path / "source.mp4")
    assert await worker(app, storage).process(video_id) == ProcessingStatus.READY
    await add_tracks(database, storage, video_id, tmp_path, VerificationStatus.DRAFT)

    tracks = (await client.get(f"{BASE}/{video_id}/captions", headers=auth(reader))).json()
    assert [(t["language"], t["format"]) for t in tracks["data"]] == [("en", "vtt")]
    root = media_root.resolve()  # noqa: ASYNC240 — test setup
    vtt = authorise(path_of(tracks["data"][0]["url"]), SIGNING_KEY, root)
    assert vtt is not None and vtt.read_text(encoding="utf-8").startswith("WEBVTT")
    text = (await client.get(f"{BASE}/{video_id}/transcript", headers=auth(reader))).json()
    segments = text["data"]["segments"]
    assert segments[0]["start_seconds"] == 0 and segments[0]["text"].startswith("Synthetic")
    pairs = zip(segments, segments[1:], strict=False)
    assert all(a["end_seconds"] <= b["start_seconds"] for a, b in pairs)


async def test_an_educational_video_needs_verified_captions_and_transcript(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    database: SecretStr,
    storage: LocalStorage,
    tmp_path: Path,
) -> None:
    clip(tmp_path / "source.mp4", seconds=12)
    video_id = await register(database, storage, tmp_path / "source.mp4", topic="article-21")
    assert await worker(app, storage).process(video_id) == ProcessingStatus.READY
    await execute(
        database,
        update(Video).values(
            verification_status=VerificationStatus.VERIFIED,
            reviewer_id=reader.user_id,
            reviewed_at=datetime.now(UTC),
        ),
    )

    async def listed() -> Response:
        return await client.get(BASE, headers=auth(reader))

    assert (await listed()).json()["data"] == []  # verified, but no tracks: not published
    await add_tracks(database, storage, video_id, tmp_path, VerificationStatus.DRAFT)
    assert (await listed()).json()["data"] == []  # tracks still unreviewed: not published
    await add_tracks(database, storage, video_id, tmp_path, VerificationStatus.VERIFIED)
    items = (await listed()).json()["data"]
    assert [i["id"] for i in items] == [str(video_id)] and items[0]["label"] is None


async def test_media_not_ready_is_409_only_for_the_reviewer_of_that_video(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    database: SecretStr,
    storage: LocalStorage,
    tmp_path: Path,
) -> None:
    """Owner decision 2026-10-19: 409 for a caller allowed to see the state; 404 otherwise."""
    clip(tmp_path / "source.mp4", seconds=8)
    video_id = await register(database, storage, tmp_path / "source.mp4", topic="article-21")
    await execute(
        database,
        update(Video).values(reviewer_id=reader.user_id, reviewed_at=datetime.now(UTC)),
    )  # still processing, not published
    mine = await client.get(f"{BASE}/{video_id}", headers=auth(reader))
    assert mine.status_code == 409 and mine.json()["error"]["code"] == "MEDIA_NOT_READY"
    play = await client.post(f"{BASE}/{video_id}/playback", headers=auth(reader))
    assert play.status_code == 409
    other = await sign_in(client, database, "video-other@example.org")
    assert (await client.get(f"{BASE}/{video_id}", headers=auth(other))).status_code == 404
    unknown = await client.get(f"{BASE}/{uuid.uuid4()}", headers=auth(reader))
    assert unknown.status_code == 404


async def test_progress_ordering_under_clock_skew_restart_and_sessions(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    database: SecretStr,
    storage: LocalStorage,
    tmp_path: Path,
) -> None:
    """Reports are ordered by server-bounded time; the client clock is not trusted alone."""
    clip(tmp_path / "source.mp4", seconds=8)
    video_id = await register(database, storage, tmp_path / "source.mp4")
    assert await worker(app, storage).process(video_id) == ProcessingStatus.READY
    now = datetime.now(UTC)

    async def at(position: int, sent: datetime, delta: int = 0) -> dict[str, object]:
        response = await report(client, reader, video_id, position, delta, at=sent)
        assert response.status_code == 200
        data: dict[str, object] = response.json()["data"]
        return data

    # Session 1: normal reports a few seconds apart.
    await at(2, now - timedelta(minutes=30))
    first = await at(6, now - timedelta(minutes=30) + timedelta(seconds=4))
    assert first["position_seconds"] == 6
    # Equal timestamp (a second report in the same instant): not newer, nothing applied.
    same = await at(7, now - timedelta(minutes=30) + timedelta(seconds=4))
    assert same == first
    # A legitimate backward seek, reported later, applies; the furthest point is kept.
    back = await at(1, now - timedelta(minutes=29))
    assert back["position_seconds"] == 1 and back["max_position_seconds"] == 6
    # An old replay of the 6 s report arriving now cannot overwrite the newer position.
    replay = await at(6, now - timedelta(minutes=30) + timedelta(seconds=4))
    assert replay == back
    # A device clock 2 hours fast: clamped to server time, so it still saves...
    fast = await at(5, now + timedelta(hours=2))
    assert fast["position_seconds"] == 5
    # ...and a corrected (server-aligned) report a moment later is newer than the clamp.
    corrected = await at(4, datetime.now(UTC) + timedelta(seconds=1))
    assert corrected["position_seconds"] == 4
    # App restart / new playback session: later reports apply as usual.
    session2 = await at(3, datetime.now(UTC) + timedelta(seconds=2))
    assert session2["position_seconds"] == 3


async def test_session_ordering_is_server_verifiable(
    app_for: Any,
    client_for: Any,
    video_settings: Any,
    reader: SignedIn,
    database: SecretStr,
    storage: LocalStorage,
    tmp_path: Path,
) -> None:
    """Proposed migration 0012: order by server-signed (session issued at, seq), not clocks."""
    app = app_for(video_settings.model_copy(update={"video_progress_sessions": True}))
    client: AsyncClient = client_for(app)
    clip(tmp_path / "source.mp4", seconds=8)
    video_id = await register(database, storage, tmp_path / "source.mp4")
    assert await worker(app, storage).process(video_id) == ProcessingStatus.READY

    async def session() -> str:
        played = await client.post(f"{BASE}/{video_id}/playback", headers=auth(reader))
        token: str = played.json()["data"]["playback_session"]
        return token

    async def put(token: str, seq: int, position: int, sent: datetime | None = None) -> Response:
        return await client.put(
            f"{BASE}/{video_id}/progress",
            json={
                "position_seconds": position,
                "watched_delta_seconds": 0,
                "sent_at": (sent or datetime.now(UTC)).isoformat(),
                "playback_session": token,
                "seq": seq,
            },
            headers={**auth(reader), "Idempotency-Key": f"k-{uuid.uuid4().hex[:16]}"},
        )

    first = await session()
    assert (await put(first, 1, 6)).json()["data"]["position_seconds"] == 6
    # A legitimate backward seek is just the next report in the session.
    back = (await put(first, 2, 2)).json()["data"]
    assert back["position_seconds"] == 2 and back["max_position_seconds"] == 6
    # A retry of seq 2, or a late replay of seq 1 — even with a fresh client timestamp after
    # any cache window — changes nothing.
    assert (await put(first, 2, 7, sent=datetime.now(UTC) + timedelta(hours=1))).json()[
        "data"
    ] == back
    assert (await put(first, 1, 6)).json()["data"] == back
    # App restart: a new session (issued later by the server) supersedes the old one...
    second = await session()
    assert (await put(second, 1, 5)).json()["data"]["position_seconds"] == 5
    # ...and a report still in flight from the older session can no longer apply.
    assert (await put(first, 3, 7)).json()["data"]["position_seconds"] == 5
    # Forged, another video's, or missing tokens are refused.
    forged = second[:-4] + ("AAAA" if not second.endswith("AAAA") else "BBBB")
    assert (await put(forged, 2, 1)).status_code == 400
    other = await client.put(
        f"{BASE}/{video_id}/progress",
        json={
            "position_seconds": 1,
            "watched_delta_seconds": 0,
            "sent_at": datetime.now(UTC).isoformat(),
        },
        headers={**auth(reader), "Idempotency-Key": "missing-token-1"},
    )
    assert other.status_code == 400


async def test_interrupted_and_duplicate_video_jobs(
    app: FastAPI,
    database: SecretStr,
    storage: LocalStorage,
    tmp_path: Path,
) -> None:
    clip(tmp_path / "source.mp4", seconds=8)
    video_id = await register(database, storage, tmp_path / "source.mp4")
    processor = worker(app, storage)
    # A crash mid-transcode: status processing, a partial package left behind.
    await execute(
        database,
        update(Video).values(
            processing_status=ProcessingStatus.PROCESSING,
            updated_at=datetime.now(UTC) - timedelta(minutes=30),
        ),
    )
    partial = tmp_path / "seg.ts"
    partial.write_bytes(b"partial")
    storage.put_file(f"videos/{video_id}/v1/360p/seg_0000.ts", partial)
    assert await processor.process(video_id) is None  # never picks up a "processing" video
    assert await processor.recover(timedelta(minutes=15)) == 1
    assert storage.list_prefix(f"videos/{video_id}/v1") == []  # partial output removed
    assert await app.state.job_queue.take() == {
        "kind": "transcode_video",
        "video_id": str(video_id),
    }
    assert await processor.process(video_id) == ProcessingStatus.READY
    assert await processor.process(video_id) is None  # a duplicate job does nothing


async def test_video_crash_mid_transcode_is_reclaimed_once_and_a_stale_worker_writes_nothing(
    app: FastAPI,
    database: SecretStr,
    storage: LocalStorage,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clip(tmp_path / "source.mp4", seconds=8)
    video_id = await register(database, storage, tmp_path / "source.mp4")
    # 1) A worker claimed it and died mid-transcode (no heartbeat for 30 min, partial files).
    await execute(
        database,
        update(Video).values(
            processing_status=ProcessingStatus.PROCESSING,
            updated_at=datetime.now(UTC) - timedelta(minutes=30),
        ),
    )
    partial = tmp_path / "seg.ts"
    partial.write_bytes(b"partial")
    storage.put_file(f"videos/{video_id}/v1/720p/seg_0000.ts", partial)
    a, b = worker(app, storage), worker(app, storage)
    counts = await asyncio.gather(
        a.recover(timedelta(minutes=15)), b.recover(timedelta(minutes=15))
    )
    assert sorted(counts) == [0, 1]  # claimed by exactly one recoverer
    assert storage.list_prefix(f"videos/{video_id}/v1") == []
    await app.state.job_queue.take()

    # 2) A worker stalls (frozen heartbeat) during transcoding; recovery reclaims; a second
    #    worker finishes; the stale one must not overwrite the result.
    monkeypatch.setattr(lease_module, "HEARTBEAT_SECONDS", 0.05)
    real_build = VideoProcessor._build

    def slow_build(self: VideoProcessor, *args: Any) -> Any:
        time.sleep(0.8)
        return real_build(self, *args)

    async def frozen(self: lease_module.Lease) -> bool:
        return True

    monkeypatch.setattr(VideoProcessor, "_build", slow_build)
    with monkeypatch.context() as patch:
        patch.setattr(lease_module.Lease, "renew", frozen)
        stale = asyncio.create_task(a.process(video_id))
        await asyncio.sleep(0.3)
        assert await a.recover(timedelta(seconds=0.2)) == 1
    await app.state.job_queue.take()
    assert await b.process(video_id) == ProcessingStatus.READY
    assert await stale is None
    rows = await execute(database, select(Video.processing_status).where(Video.id == video_id))
    assert rows[0]["processing_status"] == ProcessingStatus.READY
    assert any(f.endswith("master.m3u8") for f in storage.list_prefix(f"videos/{video_id}/v1"))
