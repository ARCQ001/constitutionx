"""JSONB column types — REQ-JSN-001, REQ-JSN-002; ADR 0010 conflict C3.

Exercises the bind and result processing that SQLAlchemy calls on every write
and read. The same behaviour against a real database is in
``tests/database/test_jsonb_writes.py``.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.db.types import JsonbContractMissingError, UnspecifiedJSONB, ValidatedJSONB
from app.schemas.jsonb.citation import Citation
from app.schemas.jsonb.visual import NodePosition

DIALECT = postgresql.dialect()  # type: ignore[no-untyped-call]
POSITION = {"x": 1.5, "y": 2.0, "layer": None}


def test_a_valid_dict_is_stored_as_canonical_json() -> None:
    column = ValidatedJSONB(NodePosition)

    assert column.process_bind_param({"x": 1, "y": 2.0, "layer": 3}, DIALECT) == {
        "x": 1.0,
        "y": 2.0,
        "layer": 3,
    }


def test_a_model_instance_is_stored_as_is() -> None:
    column = ValidatedJSONB(NodePosition)
    position = NodePosition(x=1.5, y=2.0, layer=None)

    assert column.process_bind_param(position, DIALECT) == POSITION


def test_uuid_and_date_objects_are_serialised_not_rejected() -> None:
    column = ValidatedJSONB(Citation)
    value = {
        "citation_id": UUID("7c9e6679-7425-40de-944b-e07fc1f90ae7"),
        "chunk_id": "c",
        "source_id": UUID("0b0f5c1e-2d4a-4b6c-8d9e-0f1a2b3c4d5e"),
        "document": "d",
        "authority": "a",
        "version": "1",
        "article": None,
        "part": None,
        "clause": None,
        "page": None,
        "media_id": None,
        "start_seconds": None,
        "effective_date": date(2026, 1, 26),
    }

    stored = column.process_bind_param(value, DIALECT)

    assert stored["citation_id"] == "7c9e6679-7425-40de-944b-e07fc1f90ae7"
    assert stored["effective_date"] == "2026-01-26"


@pytest.mark.parametrize(
    "invalid",
    [
        {"x": 1.5, "y": 2.0},  # missing key
        {"x": 1.5, "y": 2.0, "layer": None, "z": 0},  # unknown key
        {"x": "1.5", "y": 2.0, "layer": None},  # string for float: not coerced
        [1.5, 2.0],  # not an object at all
    ],
)
def test_an_invalid_write_raises(invalid: object) -> None:
    """REQ-JSN-002: raise, never coerce or truncate."""
    with pytest.raises(ValidationError):
        ValidatedJSONB(NodePosition).process_bind_param(invalid, DIALECT)


def test_none_is_sql_null_not_json_null() -> None:
    column = ValidatedJSONB(NodePosition)

    assert column.process_bind_param(None, DIALECT) is None
    assert column.process_result_value(None, DIALECT) is None
    impl = column.impl_instance
    assert isinstance(impl, postgresql.JSONB)
    assert impl.none_as_null is True


def test_a_stored_value_is_read_back_as_the_model() -> None:
    read = ValidatedJSONB(NodePosition).process_result_value(POSITION, DIALECT)

    assert read == NodePosition(x=1.5, y=2.0, layer=None)


def test_a_stored_value_that_no_longer_validates_raises_on_read() -> None:
    with pytest.raises(ValidationError):
        ValidatedJSONB(NodePosition).process_result_value({"x": 1.5}, DIALECT)


@pytest.mark.parametrize("value", [{"option_ids": ["a"]}, {}, [], "text", 0, False])
def test_a_column_without_a_contract_refuses_every_write(value: object) -> None:
    """ADR 0010 C3 / A4: fail closed — no free-form JSONB is ever written."""
    column = UnspecifiedJSONB("answer.given_answer")

    with pytest.raises(JsonbContractMissingError, match="answer.given_answer"):
        column.process_bind_param(value, DIALECT)


def test_a_column_without_a_contract_still_accepts_null() -> None:
    column = UnspecifiedJSONB("answer.given_answer")

    assert column.process_bind_param(None, DIALECT) is None
    assert column.process_result_value(None, DIALECT) is None
