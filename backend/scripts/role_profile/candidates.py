"""Role profiles — the source-backed "Understand your role" drafts the owner reviews (§19).

``docs/content-review/role_profile_candidates.json`` holds one profile per role, in four
sections, each item a plain-language paraphrase with the verbatim quotes it rests on and
exact references (clause, PDF and printed page, a range where a clause crosses a page):

- ``powers_and_responsibilities`` — what the office may or must do;
- ``limits_and_prohibited`` — what it may not do, or what binds it;
- ``requires_other_authority`` — decisions that need another authority, an approval or a
  procedure (each item names it in ``requires``);
- ``individual_and_collective`` — what belongs to the individual office, and what to the
  Council of Ministers, the President or Parliament (each item names its ``holder``).

Every item says who holds it, so the office is never credited with a collective or another
authority's power. A profile also lists what it does ``not_cover``. Quotes are checked
verbatim against the cited Articles in the combined Part III + Part V extraction; that is
**not** verification: a profile is served only after review, and only once its Articles are
loaded and verified. Nothing here reads or writes a database.

``to_role_candidate`` gives the Role Play role record (powers; limits and required
approvals) so a role's scenarios and its profile can never drift apart.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from scripts.learn_lesson.candidates import Reference, reference_problems
from scripts.part_iii.artifact import Artifact

CANDIDATES_PATH = (
    Path(__file__).resolve().parents[3] / "docs" / "content-review" / "role_profile_candidates.json"
)
Holder = Literal[
    "individual_office", "council_of_ministers", "president", "parliament", "constitution"
]
SECTIONS = (
    "powers_and_responsibilities",
    "limits_and_prohibited",
    "requires_other_authority",
    "individual_and_collective",
)


class ProfileError(Exception):
    """The candidate file cannot be used; nothing is loaded."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


Kind = Literal["power", "responsibility", "limit", "prohibited", "requires_approval", "who_holds"]
_SECTION_KIND: dict[str, Kind] = {
    "powers_and_responsibilities": "power",
    "limits_and_prohibited": "limit",
    "requires_other_authority": "requires_approval",
    "individual_and_collective": "who_holds",
}
_ALLOWED_KINDS: dict[str, set[str]] = {
    "powers_and_responsibilities": {"power", "responsibility"},
    "limits_and_prohibited": {"limit", "prohibited"},
    "requires_other_authority": {"requires_approval"},
    "individual_and_collective": {"who_holds"},
}


class Item(_Strict):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    holder: Holder
    #: Overrides the section's default kind (a duty is a "responsibility"; a hard bar is
    #: "prohibited"); it must fit the section.
    kind: Kind | None = None
    requires: str | None = None
    quotes: tuple[str, ...] = Field(min_length=1)
    references: tuple[Reference, ...] = Field(min_length=1)

    def article_refs(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(r.article_number for r in self.references))


class Profile(_Strict):
    role_key: str = Field(pattern=r"^[a-z][a-z0-9-]{0,63}$")
    origin: Literal["ai_generated", "human_authored"]
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    constitutional_basis: str = Field(min_length=1)
    version: str = Field(min_length=1, max_length=32)
    powers_and_responsibilities: tuple[Item, ...] = Field(min_length=1)
    limits_and_prohibited: tuple[Item, ...] = Field(min_length=1)
    requires_other_authority: tuple[Item, ...] = Field(min_length=1)
    individual_and_collective: tuple[Item, ...] = Field(min_length=1)
    not_covered: tuple[str, ...]
    source_note: str = Field(min_length=1)

    def items(self) -> list[tuple[str, Item]]:
        return [(name, item) for name in SECTIONS for item in getattr(self, name)]

    def articles(self) -> list[str]:
        return sorted({r.article_number for _, i in self.items() for r in i.references})


class _File(_Strict):
    format: Literal[1]
    status: str
    profiles: tuple[Profile, ...]


@dataclass(frozen=True)
class CandidateProfile:
    profile: Profile
    review_sha256: str


@dataclass(frozen=True)
class ProfileSet:
    profiles: tuple[CandidateProfile, ...]
    file_sha256: str

    def by_key(self) -> dict[str, CandidateProfile]:
        return {c.profile.role_key: c for c in self.profiles}


def _normal(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def _plain(official: str) -> str:
    """Article text with footnote markers and amendment brackets removed, for quote checks."""
    body = official.split("\n---\n", 1)[0]
    return _normal(re.sub(r"\[\^\d+\]|[\[\]]", "", body))


def review_fingerprint(profile: Profile, corpus: Artifact) -> str:
    texts = {n: corpus.by_number()[n].text_sha256 for n in profile.articles()}
    canonical = json.dumps(
        {
            "profile": profile.model_dump(mode="json", exclude_defaults=True),
            "article_text_sha256": texts,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _item_problems(where: str, section: str, item: Item, corpus: Artifact) -> list[str]:
    problems: list[str] = []
    if item.kind is not None and item.kind not in _ALLOWED_KINDS[section]:
        problems.append(f"{where}: kind {item.kind!r} does not fit {section}")
    if section == "requires_other_authority" and not (item.requires and item.requires.strip()):
        problems.append(f"{where}: an item needing another authority must name it in requires")
    if section != "requires_other_authority" and item.requires is not None:
        problems.append(f"{where}: only a requires_other_authority item names requires")
    for ref in item.references:
        problems += reference_problems(where, ref, corpus)
    articles = corpus.by_number()
    text = " ".join(
        _plain(articles[r.article_number].official_text)
        for r in item.references
        if r.article_number in articles
    )
    problems += [
        f"{where}: quote not verbatim in its cited Articles: {quote[:40]}…"
        for quote in item.quotes
        if _normal(quote) not in text
    ]
    return problems


def set_problems(profiles: tuple[Profile, ...], corpus: Artifact) -> list[str]:
    problems: list[str] = []
    keys = [p.role_key for p in profiles]
    if len(set(keys)) != len(keys):
        problems.append("duplicate role keys")
    for profile in profiles:
        holders = {i.holder for i in profile.individual_and_collective}
        if "individual_office" not in holders or len(holders) < 2:
            problems.append(
                f"{profile.role_key}: individual_and_collective must set the office against "
                "at least one other holder"
            )
        for index, (section, item) in enumerate(profile.items(), start=1):
            where = f"{profile.role_key}: {section} item {index} ({item.title[:30]})"
            problems += _item_problems(where, section, item, corpus)
    return problems


def read_profiles(corpus: Artifact, path: Path = CANDIDATES_PATH) -> ProfileSet:
    """The checked candidate file, or ``ProfileError`` naming every problem."""
    try:
        raw = path.read_bytes()
        parsed = _File.model_validate_json(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError):
        raise ProfileError("the candidate file cannot be read as UTF-8 text") from None
    except ValidationError as error:
        fields = sorted({".".join(str(p) for p in e["loc"]) or "file" for e in error.errors()})
        raise ProfileError(f"the candidate file is invalid at {fields[:5]}") from None
    if problems := set_problems(parsed.profiles, corpus):
        raise ProfileError("; ".join(problems))
    return ProfileSet(
        tuple(CandidateProfile(p, review_fingerprint(p, corpus)) for p in parsed.profiles),
        hashlib.sha256(raw).hexdigest(),
    )


def to_role_candidate(profile: Profile) -> dict[str, Any]:
    """The Role Play role record (ADR 0018 fields included): powers and responsibilities,
    then who holds what; limits, then decisions needing another authority."""

    def entry(section: str, item: Item) -> dict[str, Any]:
        out: dict[str, Any] = {
            "title": item.title,
            "description": item.description,
            "article_refs": list(item.article_refs()),
            "kind": item.kind or _SECTION_KIND[section],
            "holder": item.holder,
        }
        if item.requires:
            out["requires"] = item.requires
        return out

    return {
        "name": profile.name,
        "description": profile.description,
        "constitutional_basis": profile.constitutional_basis,
        "powers": [
            entry("powers_and_responsibilities", i) for i in profile.powers_and_responsibilities
        ]
        + [entry("individual_and_collective", i) for i in profile.individual_and_collective],
        "limitations": [entry("limits_and_prohibited", i) for i in profile.limits_and_prohibited]
        + [entry("requires_other_authority", i) for i in profile.requires_other_authority],
    }
