"""OpenAPI error responses shared by the content read routes — §9.2, §9.8.

Each route names the §9.2 error envelope for the statuses it can return, and a
``default`` error response for anything else (a 500, say). Declaring
``default`` also stops FastAPI advertising a 422 these routes never return:
validation failures are 400 ``VALIDATION_FAILED`` (Phase 2 evidence,
observation 6).
"""

from __future__ import annotations

from typing import Any

from app.schemas.envelope import ErrorEnvelope


def error_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """The ``responses`` mapping for a route that can fail with ``statuses``."""
    responses: dict[int | str, dict[str, Any]] = {
        status: {"model": ErrorEnvelope} for status in statuses
    }
    responses["default"] = {"model": ErrorEnvelope, "description": "Any other error (§9.2)"}
    return responses
