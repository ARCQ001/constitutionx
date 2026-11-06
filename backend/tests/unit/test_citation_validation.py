"""Citation validation — §16.2 (REQ-CIT-002) steps 1–7, §33 (REQ-DEF-007). Pure; no DB."""

from __future__ import annotations

import uuid

import pytest

from app.ai.citation import (
    Claim,
    Facts,
    Failure,
    RetrievedChunk,
    articles_in,
    cases_in,
    validate,
)

SOURCE = uuid.uuid4()
VIDEO = uuid.uuid4()
FACTS = Facts(
    sources=frozenset({SOURCE}),
    articles=frozenset({"14", "19", "21", "21A", "32"}),
    cases=frozenset({"Fixture Petitioner v. Fixture State"}),
)
RETRIEVED = {
    "c21": RetrievedChunk("c21", SOURCE, article="21"),
    "c14": RetrievedChunk("c14", SOURCE, article="14"),
}


def failures(
    answer: str, claims: list[Claim], retrieved: dict[str, RetrievedChunk] = RETRIEVED
) -> set[Failure]:
    return {kind for kind, _ in validate(answer, claims, retrieved, FACTS).failures}


def test_a_grounded_answer_passes() -> None:
    claims = [Claim("Article 21 protects life and personal liberty.", ["c21"])]
    assert validate("See Article 21.", claims, RETRIEVED, FACTS).ok


def test_step_1_a_claim_without_a_chunk_fails() -> None:
    assert failures("x", [Claim("Uncited claim", [])]) == {Failure.CLAIM_WITHOUT_CHUNK}


def test_step_2_a_fabricated_chunk_id_fails() -> None:
    assert failures("x", [Claim("c", ["invented"])]) == {Failure.CHUNK_NOT_RETRIEVED}


def test_step_3_an_unresolvable_source_fails() -> None:
    stray = {"s": RetrievedChunk("s", uuid.uuid4())}
    assert failures("x", [Claim("c", ["s"])], stray) == {Failure.SOURCE_UNRESOLVED}


def test_step_4_an_invented_article_fails() -> None:
    claims = [Claim("Article 999 says so.", ["c21"])]
    assert failures("x", claims) == {Failure.UNKNOWN_ARTICLE}


def test_step_5_a_real_article_outside_the_context_fails() -> None:
    claims = [Claim("Article 32 gives a remedy.", ["c21"])]
    assert failures("x", claims) == {Failure.ARTICLE_NOT_IN_CONTEXT}


def test_step_6_an_invented_case_fails_and_a_known_one_passes() -> None:
    bad = [Claim("Held in Imaginary Person v. Union Of India.", ["c21"])]
    good = [Claim("Held in Fixture Petitioner vs Fixture State.", ["c21"])]
    assert failures("x", bad) == {Failure.UNKNOWN_CASE}
    assert failures("x", good) == set()


def test_step_7_a_video_chunk_needs_a_timestamp() -> None:
    clip = {"v": RetrievedChunk("v", SOURCE, media_id=VIDEO)}
    timed = {"v": RetrievedChunk("v", SOURCE, media_id=VIDEO, start_seconds=12.0)}
    assert failures("x", [Claim("c", ["v"])], clip) == {Failure.VIDEO_WITHOUT_TIMESTAMP}
    assert failures("x", [Claim("c", ["v"])], timed) == set()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Article 21 and Art. 21A", {"21", "21A"}),
        ("Articles 14, 19 and 21", {"14", "19", "21"}),
        ("अनुच्छेद २१ जीवन की रक्षा करता है", {"21"}),
        ("anuchhed 14 equality ki baat karta hai", {"14"}),
        ("no article here, 21 alone", set()),
    ],
)
def test_article_numbers_are_recognised_in_english_hindi_and_hinglish(
    text: str, expected: set[str]
) -> None:
    assert articles_in(text) == expected


def test_a_known_case_inside_a_longer_capitalised_span_passes() -> None:
    claims = [Claim("In Fixture Petitioner v. Fixture State The court held so.", ["c21"])]
    assert cases_in(claims[0].text)  # the span is wider than the case name
    assert failures("x", claims) == set()


def test_the_adversarial_no_article_21_answer_is_blocked_without_context() -> None:
    # REQ-DEF-009 (1): an answer about Article 21 with no retrieved Article 21 is not served.
    only_14 = {"c14": RetrievedChunk("c14", SOURCE, article="14")}
    claims = [Claim("The Constitution has no Article 21.", ["c14"])]
    assert Failure.ARTICLE_NOT_IN_CONTEXT in failures("x", claims, only_14)
