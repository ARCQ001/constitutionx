"""The §10 schema. Importing this package registers every table on ``Base.metadata``."""

from app.db.base import Base
from app.db.models import content, identity, quiz, role_play, scenario, video, visual

__all__ = ["Base", "content", "identity", "quiz", "role_play", "scenario", "video", "visual"]
