"""Harmonic context and Roman-numeral progression planning via music21."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class HarmonicEvent:
    start_tick: int
    end_tick: int
    roman_numeral: str
    chord_name: str
    pitch_classes: tuple[int, ...]
    pitches: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.start_tick < 0 or self.end_tick <= self.start_tick:
            raise ValueError("harmonic event bounds are invalid")


@dataclass(frozen=True)
class HarmonyPlan:
    tonic: str
    mode: str
    ticks_per_bar: int
    events: tuple[HarmonicEvent, ...]
    loop: bool = False

    def chord_at(self, tick: int) -> HarmonicEvent | None:
        if not self.events or tick < self.events[0].start_tick:
            return None
        lookup_tick = int(tick)
        if self.loop:
            cycle_start = self.events[0].start_tick
            cycle_length = self.events[-1].end_tick - cycle_start
            if cycle_length > 0:
                lookup_tick = cycle_start + ((lookup_tick - cycle_start) % cycle_length)
        return next(
            (
                event for event in self.events
                if event.start_tick <= lookup_tick < event.end_tick
            ),
            None,
        )

    def pitch_class_role(self, pitch: int, tick: int) -> str:
        event = self.chord_at(tick)
        if event is None:
            return "unharmonized"
        if int(round(pitch)) % 12 in event.pitch_classes:
            return "chord_tone"
        return "non_chord_tone"


class HarmonyPlanner:
    """Create explicit chord events from a key and Roman-numeral sequence."""

    @staticmethod
    def _music21():
        try:
            from music21 import chord, key, pitch, roman
        except ImportError as exc:
            raise RuntimeError(
                "music21 is required for harmonic planning; install project requirements"
            ) from exc
        return chord, key, pitch, roman

    def plan_progression(
        self,
        tonic: str,
        mode: str,
        progression: Sequence[str],
        *,
        ticks_per_bar: int,
        bars_per_chord: int = 1,
        start_tick: int = 0,
        loop: bool = False,
    ) -> HarmonyPlan:
        if not progression:
            raise ValueError("a chord progression must contain at least one chord")
        if ticks_per_bar <= 0 or bars_per_chord <= 0 or start_tick < 0:
            raise ValueError("invalid harmonic timing")
        normalized_mode = mode.casefold()
        if normalized_mode not in {"major", "minor"}:
            raise ValueError("mode must be 'major' or 'minor'")

        _, key_module, _, roman_module = self._music21()
        key_context = key_module.Key(tonic, normalized_mode)
        chord_ticks = ticks_per_bar * bars_per_chord
        events = []
        for index, figure in enumerate(progression):
            roman_chord = roman_module.RomanNumeral(str(figure), key_context)
            chord_object = roman_chord
            notes = tuple(chord_object.pitches)
            events.append(
                HarmonicEvent(
                    start_tick=start_tick + index * chord_ticks,
                    end_tick=start_tick + (index + 1) * chord_ticks,
                    roman_numeral=str(figure),
                    chord_name=chord_object.commonName,
                    pitch_classes=tuple(
                        sorted({int(note.pitchClass) for note in notes})
                    ),
                    pitches=tuple(note.nameWithOctave for note in notes),
                )
            )
        return HarmonyPlan(
            tonic=key_context.tonic.name,
            mode=normalized_mode,
            ticks_per_bar=int(ticks_per_bar),
            events=tuple(events),
            loop=bool(loop),
        )

    @staticmethod
    def key_signature_sharps(tonic: str, mode: str = "major") -> int:
        """Return the conventional key-signature accidental count."""
        _, key_module, _, _ = HarmonyPlanner._music21()
        return int(key_module.Key(tonic, mode).sharps)


__all__ = ["HarmonicEvent", "HarmonyPlan", "HarmonyPlanner"]
