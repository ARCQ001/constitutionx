"""Video transcoding job — §21 (REQ-VID-003, REQ-VID-034, REQ-VID-036, REQ-VID-037).

One job processes one video: the master file is read from media storage, transcoded to an
HLS package with at least two renditions (``app/media/hls.py``), verified, given a poster
frame, and written under its immutable versioned prefix ``videos/{id}/{version}/``. Only then
does the row become ``ready``. Any failure removes whatever part of the package was written
and leaves the row ``failed`` — a video is never reported ready without a complete, verified
package. On a worker restart, rows left ``processing`` are queued again (the master is still
in storage). Runs only in the worker, never in a request.
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
import tempfile
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath

from sqlalchemy import select

from app.db.models.enums import ProcessingStatus
from app.db.models.video import Video
from app.media import hls
from app.media.storage import MediaStorage, StorageError
from app.schemas.jsonb.media import Rendition, RenditionList
from app.services.user_document_service import Sessions
from app.workers.lease import Lease, claim, heartbeat, reclaim_stuck
from app.workers.queue import JobQueue

_log = logging.getLogger("app.video")
KIND = "transcode_video"


class LeaseLost(Exception):
    """The job was reclaimed while this worker was still writing."""


#: A video still ``uploaded`` this long after its last update lost its queue job.
ORPHAN_AFTER = timedelta(minutes=2)


def package_prefix(video: Video) -> str:
    return str(PurePosixPath(video.hls_manifest_key).parent)


def poster(source: Path, target: Path, at_seconds: float) -> None:
    result = subprocess.run(  # noqa: S603 — fixed argv, no shell
        [
            hls.tool("ffmpeg"),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{at_seconds:.2f}",
            "-i",
            str(source),
            "-frames:v",
            "1",
            "-vf",
            "scale=-2:360",
            str(target),
        ],
        capture_output=True,
        timeout=120,
        check=False,
    )
    if result.returncode != 0 or not target.is_file():
        raise hls.TranscodeError("could not extract a poster frame")


class VideoProcessor:
    def __init__(self, sessions: Sessions, queue: JobQueue, storage: MediaStorage) -> None:
        self._sessions = sessions
        self._queue = queue
        self._storage = storage

    async def _set(self, video_id: uuid.UUID, lease: Lease, **values: object) -> bool:
        """Write the result only while the lease is still held; False if it was lost."""
        async with self._sessions() as session:
            video = await session.get(Video, video_id, with_for_update=True)
            if video is None or not (
                video.processing_status is ProcessingStatus.PROCESSING
                and video.updated_at == lease.stamp
            ):
                return False
            for name, value in values.items():
                setattr(video, name, value)
            await session.commit()
            return True

    async def process(self, video_id: uuid.UUID) -> ProcessingStatus | None:
        """Claim (atomic, only from ``uploaded``), transcode in a thread under a heartbeat,
        write the result only while the lease holds. A duplicate job, or a job whose lease was
        reclaimed after a stall, writes nothing."""
        lease = await claim(
            self._sessions,
            Video,
            Video.processing_status,
            video_id,
            from_status=ProcessingStatus.UPLOADED,
            to_status=ProcessingStatus.PROCESSING,
        )
        if lease is None:
            return None
        async with self._sessions() as session:
            video = await session.get(Video, video_id)
            assert video is not None
            master_key, manifest_key, thumb_key = (
                video.storage_key,
                video.hls_manifest_key,
                video.thumbnail_key,
            )
            prefix = package_prefix(video)
        error: Exception | None = None
        async with heartbeat(lease):
            try:
                renditions, duration = await asyncio.to_thread(
                    self._build, master_key, prefix, manifest_key, thumb_key, lease.gone
                )
            except (
                hls.TranscodeError,
                StorageError,
                OSError,
                subprocess.TimeoutExpired,
                LeaseLost,
            ) as caught:
                error = caught
        if lease.gone() or isinstance(error, LeaseLost):
            return None  # reclaimed: the new owner clears the prefix and transcodes again
        if error is not None:
            if await self._set(video_id, lease, processing_status=ProcessingStatus.FAILED):
                removed = self._storage.delete_prefix(prefix)
                _log.warning(
                    "video_failed", extra={"reason": type(error).__name__, "removed": removed}
                )
                return ProcessingStatus.FAILED
            return None
        if await self._set(
            video_id,
            lease,
            processing_status=ProcessingStatus.READY,
            renditions=RenditionList(renditions=renditions),
            duration_seconds=max(1, round(duration)),
        ):
            return ProcessingStatus.READY
        return None

    def _build(
        self,
        master_key: str,
        prefix: str,
        manifest_key: str,
        thumb_key: str,
        lost: Callable[[], bool] = lambda: False,
    ) -> tuple[list[Rendition], float]:
        if self._storage.list_prefix(prefix):
            raise StorageError("the package prefix is not empty")  # never overwrite (REQ-VID-037)
        with tempfile.TemporaryDirectory(prefix="cx-video-") as tmp:
            work = Path(tmp)
            master = work / ("master" + PurePosixPath(master_key).suffix)
            self._storage.get_file(master_key, master)
            height, duration, _ = hls.probe(master)
            out = work / "hls"
            made = hls.transcode(master, out)
            poster(master, work / "poster.jpg", min(1.0, duration / 2))
            for file in sorted(p for p in out.rglob("*") if p.is_file()):
                if lost():
                    raise LeaseLost  # stop writing into a prefix that is no longer ours
                self._storage.put_file(f"{prefix}/{file.relative_to(out).as_posix()}", file)
            self._storage.put_file(thumb_key, work / "poster.jpg")
            if not self._storage.exists(manifest_key):
                raise hls.TranscodeError("the master playlist was not stored")
        aspect = height or 1
        renditions = [
            Rendition(
                label=r.name,
                width=round(r.height * 16 / 9) if aspect else 0,
                height=r.height,
                bitrate_kbps=r.video_kbps,
                codec="h264",
                storage_key=f"{prefix}/{r.name}/index.m3u8",
            )
            for r in made
        ]
        return renditions, duration

    async def recover(
        self, stuck_after: timedelta = timedelta(0), now: datetime | None = None
    ) -> int:
        """Requeue interrupted videos; never lose one, never transcode one twice at once.

        Videos left ``processing`` with no heartbeat since ``stuck_after`` (at worker start,
        all of them) are reclaimed atomically, their partial package removed, and queued
        again; a video still ``uploaded`` after ``ORPHAN_AFTER`` lost its job and is queued
        again (the master is still in storage). Returns how many were queued."""
        now = now or datetime.now(UTC)
        reclaimed = await reclaim_stuck(
            self._sessions,
            Video,
            Video.processing_status,
            processing=ProcessingStatus.PROCESSING,
            back_to=ProcessingStatus.UPLOADED,
            cutoff=now - stuck_after,
        )
        async with self._sessions() as session:
            for video in (
                await session.execute(select(Video).where(Video.id.in_(reclaimed)))
            ).scalars():
                self._storage.delete_prefix(package_prefix(video))  # partial output only
            orphans = (
                (
                    await session.execute(
                        select(Video.id).where(
                            Video.processing_status == ProcessingStatus.UPLOADED,
                            Video.updated_at < now - ORPHAN_AFTER,
                        )
                    )
                )
                .scalars()
                .all()
            )
        ids = set(reclaimed) | set(orphans)
        for video_id in ids:
            await self._queue.enqueue(KIND, video_id=str(video_id))
        return len(ids)
