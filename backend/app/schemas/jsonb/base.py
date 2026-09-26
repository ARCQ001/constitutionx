"""Common configuration for every §11 JSONB model."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class JsonbModel(BaseModel):
    """Strict, closed and immutable.

    * ``extra="forbid"`` — unknown keys are rejected (§11).
    * ``strict=True`` — a value of the wrong type raises instead of being
      coerced (REQ-JSN-002). JSON has a single number type, so a JSON integer is
      accepted where §11 says ``float``; every other cross-type value is refused.
    * ``frozen=True`` — a stored value is replaced, never mutated in place.

    Every key in a §11 shape is required. ``|null`` in §11 means the key must be
    present and may hold ``null``.
    """

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
