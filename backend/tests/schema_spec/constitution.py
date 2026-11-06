"""The whole-Constitution Learn tables — proposed migration 0013 (ADR 0019).

Transcribed from the proposal in ``docs/adr/0019-whole-constitution-learn.md``, not from the
models, so the models and the migration agree only if both match it.
"""

from __future__ import annotations

from tests.schema_spec.spec import Col, Table, jsonb, opt, ref, req

_SHA = "~ '^[0-9a-f]{64}$'"
_LEGAL = "legal_status = ANY (ARRAY['omitted'::text, 'text_printed'::text])"
_LAYOUT = "layout = ANY (ARRAY['paragraphs'::text, 'lines'::text, 'structured'::text])"


def _governed() -> dict[str, Col]:
    return {
        "verification_status": req("verification_status"),
        "reviewer_id": ref("user", "RESTRICT", nullable=True),
        "reviewed_at": opt("timestamptz"),
    }


TABLES: dict[str, Table] = {
    "constitution_node": Table(
        columns={
            "source_id": ref("content_source", "RESTRICT"),
            "key": req("text"),
            "kind": req("text"),
            "ident": req("text"),
            "title": opt("text"),
            "contents_title": opt("text"),
            "parent_id": ref("constitution_node", "RESTRICT", nullable=True),
            "order_index": req("int4"),
            "legal_status": req("text"),
            "official_text": opt("text"),
            "layout": req("text"),
            "indents": jsonb("LayoutIndents"),
            "structure": jsonb("Structure"),
            "source_pages": jsonb("SourcePages", nullable=False),
            "notes": jsonb("SourceNotes", nullable=False),
            "text_sha256": req("text"),
            **_governed(),
            "supersedes_id": ref("constitution_node", "RESTRICT", nullable=True),
            "superseded_by_id": opt("uuid"),
        },
        checks=(
            "kind = ANY (ARRAY['preamble'::text, 'part'::text, 'chapter'::text, "
            "'subheading'::text, 'schedule'::text, 'schedule_part'::text, 'appendix'::text])",
            _LEGAL,
            _LAYOUT,
            f"text_sha256 {_SHA}",
        ),
        indexes={
            "uq_constitution_node_current_key": ("source_id", "key"),
            "ix_constitution_node_parent_id": ("parent_id",),
        },
    ),
    "article_source_detail": Table(
        columns={
            "article_id": ref("article", "RESTRICT"),
            "node_id": ref("constitution_node", "RESTRICT", nullable=True),
            "order_index": req("int4"),
            "legal_status": req("text"),
            "contents_title": opt("text"),
            "body_title": opt("text"),
            "layout": req("text"),
            "indents": jsonb("LayoutIndents"),
            "structure": jsonb("Structure"),
            "source_pages": jsonb("SourcePages", nullable=False),
            "notes": jsonb("SourceNotes", nullable=False),
            "text_sha256": req("text"),
            "extractor_version": req("text"),
        },
        unique=(("article_id",),),
        checks=(_LEGAL, _LAYOUT, f"text_sha256 {_SHA}"),
        indexes={"ix_article_source_detail_order_index": ("order_index",)},
    ),
    "article_explanation": Table(
        columns={
            "article_id": ref("article", "RESTRICT"),
            "language": req("text"),
            "version": req("int4"),
            "body": jsonb("ExplanationBody", nullable=False),
            "body_sha256": req("text"),
            "source_id": ref("content_source", "RESTRICT"),
            **_governed(),
            "supersedes_id": ref("article_explanation", "RESTRICT", nullable=True),
            "superseded_by_id": opt("uuid"),
        },
        unique=(("article_id", "language", "version"),),
        checks=(
            "language = ANY (ARRAY['en'::text, 'hi'::text, 'hi-Latn'::text])",
            "version >= 1",
            f"body_sha256 {_SHA}",
        ),
        indexes={"ix_article_explanation_article_id": ("article_id",)},
    ),
    "constitution_node_explanation": Table(
        columns={
            "node_id": ref("constitution_node", "RESTRICT"),
            "language": req("text"),
            "version": req("int4"),
            "body": jsonb("ExplanationBody", nullable=False),
            "body_sha256": req("text"),
            "source_id": ref("content_source", "RESTRICT"),
            **_governed(),
            "supersedes_id": ref("constitution_node_explanation", "RESTRICT", nullable=True),
            "superseded_by_id": opt("uuid"),
        },
        unique=(("node_id", "language", "version"),),
        checks=(
            "language = ANY (ARRAY['en'::text, 'hi'::text, 'hi-Latn'::text])",
            "version >= 1",
            f"body_sha256 {_SHA}",
        ),
        indexes={"ix_constitution_node_explanation_node_id": ("node_id",)},
    ),
}
