"""The Constitution Amendment Act tables — proposed migration 0014.

Transcribed from the proposal in ``docs/content-review/learn/decision-packet-0014.md``, not
from the models, so the models and the migration agree only if both match it.
"""

from __future__ import annotations

from tests.schema_spec.spec import Table, opt, ref, req

_SHA = "~ '^[0-9a-f]{64}$'"

TABLES: dict[str, Table] = {
    "amendment_act": Table(
        columns={
            "source_id": ref("content_source", "RESTRICT"),
            "number": req("int4"),
            "year": req("int4"),
            "title": req("text"),
            "long_title": opt("text"),
            "language": req("text"),
            "enacted_text": req("text"),
            "text_sha256": req("text"),
            "objects_and_reasons": opt("text"),
            "assent_date": opt("date"),
            "commencement": opt("text"),
            "source_url": req("text"),
            "file_sha256": req("text"),
            "file_pages": req("int4"),
            "text_method": req("text"),
            "verification_status": req("verification_status"),
            "reviewer_id": ref("user", "RESTRICT", nullable=True),
            "reviewed_at": opt("timestamptz"),
            "supersedes_id": ref("amendment_act", "RESTRICT", nullable=True),
            "superseded_by_id": opt("uuid"),
        },
        checks=(
            "number >= 1",
            "language = ANY (ARRAY['en'::text, 'hi'::text, 'hi-Latn'::text])",
            "text_method = ANY (ARRAY['text_layer'::text, 'ocr'::text])",
            f"text_sha256 {_SHA}",
            f"file_sha256 {_SHA}",
            "file_pages >= 1",
        ),
        indexes={"uq_amendment_act_current_number": ("number", "language")},
    ),
    "amendment_act_section": Table(
        columns={
            "act_id": ref("amendment_act", "RESTRICT"),
            "ordinal": req("int4"),
            "number": req("text"),
            "heading": opt("text"),
            "text": req("text"),
            "text_sha256": req("text"),
            "pdf_page_first": req("int4"),
            "pdf_page_last": req("int4"),
        },
        unique=(("act_id", "ordinal"),),
        checks=(
            "ordinal >= 1",
            "pdf_page_first >= 1 AND pdf_page_last >= pdf_page_first",
            f"text_sha256 {_SHA}",
        ),
    ),
    "amendment_act_provision": Table(
        columns={
            "section_id": ref("amendment_act_section", "RESTRICT"),
            "target_key": req("text"),
            "effect": req("text"),
            "as_printed": req("text"),
        },
        unique=(("section_id", "target_key", "effect"),),
        checks=(
            "effect = ANY (ARRAY['inserted'::text, 'substituted'::text, 'omitted'::text, "
            "'amended'::text, 'renumbered'::text, 'other'::text])",
        ),
        indexes={"ix_amendment_act_provision_target_key": ("target_key",)},
    ),
}
