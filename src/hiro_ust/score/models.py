"""Canonical, format-independent musical score models.

All positions and durations are integer ticks. Pitch is MIDI semitones and may
contain fractional values for quarter-tone or cent-level tuning.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable


@dataclass(frozen=True)
class TimeSignature:
    numerator: int = 4
    denominator: int = 4

    def __post_init__(self) -> None:
        if self.numerator < 1:
            raise ValueError("time-signature numerator must be positive")
        if self.denominator < 1 or self.denominator & (self.denominator - 1):
            raise ValueError("time-signature denominator must be a positive power of two")

    def ticks_per_bar(self, resolution: int = 480) -> int:
        if resolution < 1:
            raise ValueError("resolution must be positive")
        numerator = resolution * 4 * self.numerator
        if numerator % self.denominator:
            raise ValueError("time signature cannot be represented at this resolution")
        return numerator // self.denominator

    def ticks_per_beat(self, resolution: int = 480) -> int:
        if resolution < 1:
            raise ValueError("resolution must be positive")
        numerator = resolution * 4
        if numerator % self.denominator:
            raise ValueError("beat unit cannot be represented at this resolution")
        return numerator // self.denominator


@dataclass(frozen=True)
class TempoChange:
    position: int
    bpm: float

    def __post_init__(self) -> None:
        if self.position < 0:
            raise ValueError("tempo position cannot be negative")
        if self.bpm <= 0:
            raise ValueError("tempo must be positive")


@dataclass(frozen=True)
class ScoreNote:
    position: int
    duration: int
    pitch: float
    lyric: str
    phoneme: str = ""
    section_index: int = 0
    line_index: int = 0
    velocity: int = 80
    accent: bool = False

    def __post_init__(self) -> None:
        if self.position < 0:
            raise ValueError("note position cannot be negative")
        if self.duration <= 0:
            raise ValueError("note duration must be positive")
        if not 0 <= self.pitch <= 127:
            raise ValueError("MIDI pitch must be between 0 and 127")
        if not 0 <= self.velocity <= 127:
            raise ValueError("velocity must be between 0 and 127")

    @property
    def end_tick(self) -> int:
        return self.position + self.duration


@dataclass(frozen=True)
class ScoreSection:
    name: str
    start_tick: int
    end_tick: int
    index: int
    family: str = "main"
    role: str = "section"

    def __post_init__(self) -> None:
        if self.start_tick < 0 or self.end_tick < self.start_tick:
            raise ValueError("section bounds are invalid")
        if self.index < 0:
            raise ValueError("section index cannot be negative")


@dataclass
class Score:
    """A complete monophonic score independent of UST/USTX serialization."""

    name: str
    tempo: float = 120.0
    resolution: int = 480
    meter: TimeSignature = field(default_factory=TimeSignature)
    key_signature: str = "C"
    notes: list[ScoreNote] = field(default_factory=list)
    sections: list[ScoreSection] = field(default_factory=list)
    tempo_changes: list[TempoChange] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("score name cannot be empty")
        if self.tempo <= 0:
            raise ValueError("score tempo must be positive")
        if self.resolution < 1:
            raise ValueError("score resolution must be positive")
        self.meter.ticks_per_bar(self.resolution)

    @property
    def ticks_per_bar(self) -> int:
        return self.meter.ticks_per_bar(self.resolution)

    @property
    def ticks_per_beat(self) -> int:
        return self.meter.ticks_per_beat(self.resolution)

    @property
    def duration_ticks(self) -> int:
        note_end = max((note.end_tick for note in self.notes), default=0)
        section_end = max((section.end_tick for section in self.sections), default=0)
        return max(note_end, section_end)

    def add_notes(self, notes: Iterable[ScoreNote]) -> None:
        self.notes.extend(notes)

    def validate(self, *, allow_overlaps: bool = False) -> None:
        ordered = sorted(self.notes, key=lambda note: (note.position, note.end_tick))
        if ordered != self.notes:
            raise ValueError("score notes must be ordered by position")
        if not allow_overlaps:
            for previous, current in zip(ordered, ordered[1:]):
                if current.position < previous.end_tick:
                    raise ValueError(
                        f"monophonic notes overlap at tick {current.position}"
                    )
        for section in self.sections:
            if section.end_tick > self.duration_ticks:
                raise ValueError(f"section {section.name!r} exceeds score duration")
        ordered_tempos = sorted(self.tempo_changes, key=lambda event: event.position)
        if ordered_tempos != self.tempo_changes:
            raise ValueError("tempo changes must be ordered by position")
