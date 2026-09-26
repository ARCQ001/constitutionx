"""Video JSONB — §11.9 ``RenditionList`` and §11.10 ``TranscriptSegments``."""

from __future__ import annotations

from app.schemas.jsonb.base import JsonbModel


class Rendition(JsonbModel):
    label: str
    width: int
    height: int
    bitrate_kbps: int
    codec: str
    storage_key: str


class RenditionList(JsonbModel):
    """``video.renditions`` — §11.9."""

    renditions: list[Rendition]


class TranscriptSegment(JsonbModel):
    index: int
    start_seconds: float
    end_seconds: float
    text: str
    chunk_id: str | None


class TranscriptSegments(JsonbModel):
    """``video_transcript.segments`` — §11.10."""

    segments: list[TranscriptSegment]
