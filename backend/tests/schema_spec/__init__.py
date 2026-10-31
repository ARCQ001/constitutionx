"""§10 transcribed as test data — the contract the schema is checked against.

Written from ``docs/purpose.md`` §10 and the decisions in ADR 0010, **not** from
the ORM models, so a model and this transcription only agree if both match the
specification. The unit tests compare it with the SQLAlchemy metadata; the
database tests compare it with the schema the migrations actually build.
"""

from __future__ import annotations

from tests.schema_spec.ai_teacher import TABLES as AI_TEACHER
from tests.schema_spec.amendment import TABLES as AMENDMENT
from tests.schema_spec.constitution import TABLES as CONSTITUTION
from tests.schema_spec.identity_content import TABLES as IDENTITY_CONTENT
from tests.schema_spec.learning import TABLES as LEARNING
from tests.schema_spec.spec import UNSPECIFIED, Col, Table

TABLES: dict[str, Table] = {
    **IDENTITY_CONTENT,
    **LEARNING,
    **AI_TEACHER,
    **CONSTITUTION,
    **AMENDMENT,
}

__all__ = ["TABLES", "UNSPECIFIED", "Col", "Table"]
