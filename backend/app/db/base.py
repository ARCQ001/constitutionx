"""Declarative base for the §10 schema — REQ-DB-001.

* **Deterministic names.** Every primary key, foreign key, unique, check and
  index gets a name from ``NAMING_CONVENTION``, so the migrations can name each
  constraint explicitly and reversibly (P3-D3). The few names that would exceed
  PostgreSQL's 63-character limit are given explicitly where they are declared.
* **Every table** has ``id UUID PK``, ``created_at`` and ``updated_at``
  (REQ-DB-001). Both timestamps are ``NOT NULL DEFAULT now()`` (ADR 0010, A5);
  ``updated_at`` is refreshed on every ORM or Core update.
* **Type mapping** for columns §10 lists without a type: text → ``TEXT``, a
  point in time → ``TIMESTAMPTZ`` (UTC, §9.1), ``DATE`` and ``UUID`` natively.
  Nullability comes from the annotation, following ADR 0010 option B.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, MetaData, Text, Uuid, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {
        str: Text(),
        datetime: DateTime(timezone=True),
        date: Date(),
        uuid.UUID: Uuid(),
    }


class Record:
    """``id UUID PK``, ``created_at`` and ``updated_at`` — required on every table."""

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
        sort_order=-10,
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), sort_order=10)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), sort_order=10
    )
