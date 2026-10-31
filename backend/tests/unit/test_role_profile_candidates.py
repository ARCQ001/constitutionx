"""Part V source extraction, role profiles and the Prime Minister drafts (§19). No database.

Every draft here is unreviewed: these tests prove the checks, not the content.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from scripts.part_iii.artifact import ArtifactError
from scripts.part_v.artifact import combined_corpus, read_part_v_artifact
from scripts.part_v.extract import EXPECTED_NUMBERS, OUTPUT_NAME
from scripts.role_play.candidates import read_candidates as read_role_play
from scripts.role_profile.candidates import (
    CANDIDATES_PATH,
    ProfileError,
    read_profiles,
    to_role_candidate,
)
from scripts.scenario.candidates import read_candidates as read_scenarios

DOCS = Path(__file__).resolve().parents[3] / "docs" / "content-review"
CORPUS = combined_corpus()
COMMITTED: dict[str, Any] = json.loads(CANDIDATES_PATH.read_text(encoding="utf-8"))


def test_part_v_holds_exactly_the_extracted_articles_with_derived_pages() -> None:
    part_v = read_part_v_artifact()
    assert tuple(a.number for a in part_v.articles) == EXPECTED_NUMBERS
    a75 = part_v.by_number()["75"]
    assert (a75.pdf_pages, a75.printed_pages) == ((65, 66), (34, 35))


def test_a_tampered_part_v_file_is_refused(tmp_path: Path) -> None:
    from scripts.part_iii.source import MANIFEST_NAME, PROCESSED_DIR

    for name in (OUTPUT_NAME, MANIFEST_NAME):
        (tmp_path / name).write_bytes((PROCESSED_DIR / name).read_bytes())
    target = tmp_path / OUTPUT_NAME
    target.write_bytes(target.read_bytes().replace(b"fifteen per cent", b"twenty per cent"))
    with pytest.raises(ArtifactError, match="checksum"):
        read_part_v_artifact(tmp_path)


def _write(tmp_path: Path, change: Any) -> Path:
    data = json.loads(json.dumps(COMMITTED))
    change(data["profiles"][0])
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _bad_quote(p: Any) -> None:
    p["powers_and_responsibilities"][0]["quotes"] = ["The Prime Minister may dissolve Parliament"]


def _missing_requires(p: Any) -> None:
    p["requires_other_authority"][0]["requires"] = None


def _stray_requires(p: Any) -> None:
    p["limits_and_prohibited"][0]["requires"] = "the President"


def _page(p: Any) -> None:
    p["limits_and_prohibited"][2]["references"][0]["pdf_page"] = 65  # 75(5) is on PDF 66


def _no_contrast(p: Any) -> None:
    for item in p["individual_and_collective"]:
        item["holder"] = "individual_office"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_bad_quote, "quote not verbatim"),
        (_missing_requires, "must name it in requires"),
        (_stray_requires, "only a requires_other_authority item"),
        (_no_contrast, "at least one other holder"),
    ],
)
def test_a_bad_profile_is_refused(tmp_path: Path, change: Any, message: str) -> None:
    with pytest.raises(ProfileError, match=message):
        read_profiles(CORPUS, _write(tmp_path, change))


def test_a_page_inside_the_article_range_is_accepted_but_clause_pages_need_review(
    tmp_path: Path,
) -> None:
    """PDF 65 is inside Article 75's range, so the tooling cannot catch a wrong clause page:
    exact clause pages are a reviewer check (the profile cites 75(5) on PDF 66)."""
    read_profiles(CORPUS, _write(tmp_path, _page))


def test_the_prime_minister_scenario_role_is_exactly_the_profile() -> None:
    profile = read_profiles(CORPUS).by_key()["role-prime-minister"].profile
    scenarios = read_role_play(CORPUS, DOCS / "role_play_pm_candidates.json")
    (scenario,) = scenarios.scenarios
    assert scenario.scenario.role.model_dump(mode="json", exclude_defaults=True) == (
        to_role_candidate(profile)
    )


def test_the_prime_minister_rule_set_passes_the_scenario_checks() -> None:
    (candidate,) = read_scenarios(CORPUS, DOCS / "scenario_pm_candidates.json").scenarios
    statuses = {r.status for r in candidate.scenario.rules}
    assert statuses == {"permitted", "prohibited", "conditional"}
    conditional = [r for r in candidate.scenario.rules if r.status == "conditional"]
    assert all(r.conditions_needed for r in conditional)


def test_a_role_from_a_profile_needs_that_exact_profile_approved() -> None:
    """ADR 0018: approving situations never approves their role's profile."""
    from scripts.role_profile import ledger as pl

    profiles = read_profiles(CORPUS)
    current = profiles.by_key()["role-prime-minister"].review_sha256
    roles = {"rp-prime-minister-first-weeks": "Prime Minister", "rp-arrest-article-22": "Police"}

    def decision(sha: str) -> pl.ProfileDecision:
        return pl.ProfileDecision(
            role_key="role-prime-minister",
            review_sha256=sha,
            source_sha256="4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b",
            reviewer_email="owner@example.test",
            reviewed_at="2026-10-20T10:00:00Z",
            decision="approved",
            checks=pl.Checks(
                items_match_cited_clauses=True,
                power_holders_correct=True,
                required_authorities_and_procedures_correct=True,
                quotes_citations_and_pages_correct=True,
                nothing_reads_as_legal_advice=True,
            ),
            notes="Synthetic test decision.",
        )

    blocked = pl.profile_problems(roles, [], profiles)
    assert len(blocked) == 1 and "rp-prime-minister-first-weeks" in blocked[0]
    assert pl.profile_problems(roles, [decision(current)], profiles) == []
    assert pl.profile_problems(roles, [decision("0" * 64)], profiles)  # stale: still blocked
