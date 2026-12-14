"""Format-independent score representation and timeline tools."""

from .models import Score, ScoreNote, ScoreSection, TempoChange, TimeSignature
from .timeline import MusicalPosition, TickTimeline

__all__ = [
    "Score", "ScoreNote", "ScoreSection", "TempoChange", "TimeSignature",
    "MusicalPosition", "TickTimeline",
]

from .interchange import (
    FORMAT as INTERCHANGE_FORMAT,
    SCHEMA_VERSION as INTERCHANGE_SCHEMA_VERSION,
    score_from_interchange,
    score_to_interchange,
)
