"""JSONB column types that enforce §11 — REQ-JSN-001, REQ-JSN-002.

``ValidatedJSONB(Model)`` binds a JSONB column to its §11 model. Every write is
validated in strict mode and raises on failure — nothing is coerced, truncated
or silently dropped (REQ-JSN-002). What is stored is the model's canonical JSON,
and what is read back is a model instance.

``UnspecifiedJSONB`` is for a §10 JSONB column whose §11 contract does not
exist. It refuses every non-null write, so no free-form JSONB can reach the
database while the contract is missing (ADR 0010, conflict C3).

Python ``None`` is stored as SQL ``NULL``, never as the JSON value ``null``.
"""

from __future__ import annotations

from typing import Any, TypeVar

from pydantic import BaseModel
from pydantic_core import to_json
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator

ModelT = TypeVar("ModelT", bound=BaseModel)


class JsonbContractMissingError(ValueError):
    """A write to a JSONB column that has no §11 contract."""


class ValidatedJSONB(TypeDecorator[ModelT]):
    """A JSONB column whose every value is an instance of ``model``."""

    impl = JSONB
    cache_ok = True

    def __init__(self, model: type[ModelT]) -> None:
        super().__init__(none_as_null=True)
        self.model = model

    def _validate(self, value: object) -> ModelT:
        if type(value) is self.model:
            return value  # already validated and frozen
        # Serialise, then validate as JSON: the strict JSON rules apply, so a
        # dict carrying UUID or date objects is accepted, a mistyped value is not.
        return self.model.model_validate_json(to_json(value))

    def process_bind_param(self, value: object, _dialect: Dialect) -> Any:
        if value is None:
            return None
        return self._validate(value).model_dump(mode="json")

    def process_result_value(self, value: object, _dialect: Dialect) -> ModelT | None:
        if value is None:
            return None
        return self._validate(value)


class UnspecifiedJSONB(TypeDecorator[Any]):
    """A §10 JSONB column with no §11 model: every non-null write is refused."""

    impl = JSONB
    cache_ok = True

    def __init__(self, column: str) -> None:
        super().__init__(none_as_null=True)
        self.column = column

    def process_bind_param(self, value: object, _dialect: Dialect) -> Any:
        if value is None:
            return None
        raise JsonbContractMissingError(
            f"{self.column} has no JSONB contract in §11; writes are refused until the "
            "specification defines one (ADR 0010, C3)"
        )

    def process_result_value(self, value: object, _dialect: Dialect) -> Any:
        return value
