"""Tick-to-musical-position utilities used by planners and exporters."""
from __future__ import annotations

from dataclasses import dataclass

from .models import TimeSignature


@dataclass(frozen=True)
class MusicalPosition:
    bar: int
    beat: int
    tick_in_beat: int


class TickTimeline:
    def __init__(
        self, resolution: int = 480, meter: TimeSignature | None = None
    ) -> None:
        self.resolution = int(resolution)
        self.meter = meter or TimeSignature()
        self.ticks_per_bar = self.meter.ticks_per_bar(self.resolution)
        self.ticks_per_beat = self.meter.ticks_per_beat(self.resolution)

    def locate(self, tick: int) -> MusicalPosition:
        if tick < 0:
            raise ValueError("tick cannot be negative")
        bar_index, in_bar = divmod(int(tick), self.ticks_per_bar)
        beat_index, tick_in_beat = divmod(in_bar, self.ticks_per_beat)
        return MusicalPosition(
            bar=bar_index + 1,
            beat=beat_index + 1,
            tick_in_beat=tick_in_beat,
        )

    def quantize(self, tick: int, grid: int = 60) -> int:
        if tick < 0:
            raise ValueError("tick cannot be negative")
        if grid < 1:
            raise ValueError("grid must be positive")
        return int(round(tick / grid) * grid)

    def next_bar(self, tick: int, *, inclusive: bool = False) -> int:
        if tick < 0:
            raise ValueError("tick cannot be negative")
        quotient, remainder = divmod(int(tick), self.ticks_per_bar)
        if remainder == 0 and inclusive:
            return int(tick)
        return (quotient + 1) * self.ticks_per_bar
