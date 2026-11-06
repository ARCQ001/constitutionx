"""The operator video tool's input checks (scripts/video_ingest.py): no database needed."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.video_ingest import (
    AGENT_NOTES,
    OWNER_EMAIL,
    Refused,
    _arguments,
    _publishable,
    parse_vtt,
    transcript_segments,
)

SAMPLE = Path(__file__).parents[3] / "docs" / "operator" / "video-sample"


def test_the_sample_captions_and_transcript_parse() -> None:
    cues = parse_vtt((SAMPLE / "sample.en.vtt").read_text(encoding="utf-8"))
    assert [(c.start, c.end) for c in cues] == [(0.0, 5.0), (5.0, 10.0), (10.0, 15.0)]
    segments = transcript_segments(cues, SAMPLE / "sample.transcript.json")
    assert [s["text"] for s in segments] == [c.text for c in cues]


def test_without_a_transcript_file_the_cues_are_the_transcript() -> None:
    cues = parse_vtt("WEBVTT\n\n00:01.000 --> 00:02.500\nHello\nthere\n")
    assert transcript_segments(cues, None) == [
        {
            "index": 0,
            "start_seconds": 1.0,
            "end_seconds": 2.5,
            "text": "Hello there",
            "chunk_id": None,
        }
    ]


@pytest.mark.parametrize(
    "text",
    [
        "1\n00:00:01,000 --> 00:00:02,000\nSRT\n",
        "WEBVTT\n\n",
        "WEBVTT\n\n00:00:05.000 --> 00:00:01.000\nback\n",
    ],
)
def test_srt_empty_or_backwards_captions_are_refused(text: str) -> None:
    with pytest.raises(Refused):
        parse_vtt(text)


def test_a_transcript_segment_without_text_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "t.json"
    bad.write_text(json.dumps([{"start": 0, "end": 1, "text": " "}]), encoding="utf-8")
    with pytest.raises(Refused):
        transcript_segments(parse_vtt("WEBVTT\n\n00:00.000 --> 00:01.000\nx\n"), bad)


async def test_agent_checked_publication_never_names_the_owner() -> None:
    args = _arguments(
        ["publish", "--id", "x", "--reviewer", OWNER_EMAIL, "--confirm", "--standing-authorization"]
    )
    with pytest.raises(Refused, match="agent's account"):
        await _publishable(None, args)
    assert "Not reviewed personally by the owner" in AGENT_NOTES
