"""The vocabulary the §10 transcription is written in.

Conventions:

* ``id``, ``created_at`` and ``updated_at`` are on every table (REQ-DB-001) and
  are checked separately, so the section files do not repeat them.
* ``udt`` is PostgreSQL's type name as ``information_schema`` reports it
  (``text``, ``int4``, ``timestamptz``, an enum's name, ``numeric(5,2)``, ...).
* Nullability follows ADR 0010 option B plus decision A5.
* ``default`` is PostgreSQL's rendering, and only where §10 specifies one.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Col:
    udt: str
    nullable: bool = False
    default: str | None = None
    references: tuple[str, str] | None = None  # (table, ON DELETE action)
    jsonb_model: str | None = None  # the §11 model; UNSPECIFIED = fail-closed


@dataclass(frozen=True)
class Table:
    columns: dict[str, Col]
    unique: tuple[tuple[str, ...], ...] = ()
    checks: tuple[str, ...] = ()
    indexes: dict[str, tuple[str, ...]] = field(default_factory=dict)


#: ``answer.given_answer``: JSONB in §10 with no §11 model (ADR 0010, C3 / A4).
UNSPECIFIED = "UNSPECIFIED"


def req(udt: str, default: str | None = None) -> Col:
    return Col(udt, nullable=False, default=default)


def opt(udt: str, default: str | None = None) -> Col:
    return Col(udt, nullable=True, default=default)


def ref(table: str, on_delete: str, *, nullable: bool = False) -> Col:
    return Col("uuid", nullable=nullable, references=(table, on_delete))


def jsonb(model: str, *, nullable: bool = True) -> Col:
    return Col("jsonb", nullable=nullable, jsonb_model=model)


def governance() -> dict[str, Col]:
    """Governance columns of authoritative content (§12; ADR 0010 option B, A5, P3-D4)."""
    return {
        "source_id": ref("content_source", "RESTRICT"),
        "verification_status": req("verification_status"),  # NOT NULL, no default
        "reviewer_id": ref("user", "RESTRICT", nullable=True),
        "reviewed_at": opt("timestamptz"),
    }
