"""The §10 schema. Importing this package registers every table on ``Base.metadata``."""

from app.db.base import Base
from app.db.models import (
    ai_teacher,
    amendment,
    constitution,
    content,
    identity,
    quiz,
    role_play,
    scenario,
    video,
    visual,
)

__all__ = [
    "Base",
    "ai_teacher",
    "amendment",
    "constitution",
    "content",
    "identity",
    "quiz",
    "role_play",
    "scenario",
    "video",
    "visual",
]
