"""Reusable pitch-and-rhythm motifs for repeated lyric phrases."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Sequence


@dataclass(frozen=True)
class PhraseMotif:
    fingerprint: str
    intervals: tuple[int, ...]
    duration_ratios: tuple[float, ...]
    source_role: str
    source_phrase: tuple[str, ...]
    source_anchor: int


@dataclass(frozen=True)
class MotifApplication:
    pitches: tuple[int, ...]
    durations: tuple[int, ...]
    reused: bool
    transform: str
    fingerprint: str


class PhraseMotifMemory:
    """Remember a phrase's interval contour and rhythmic proportions.

    Motifs are keyed by phoneme sequence rather than line position, so repeated
    lyric text can recall a recognisable phrase in another part of the song.
    Final-chorus returns receive a restrained transposition and rhythmic
    augmentation while preserving the phrase's internal interval/rhythm shape.
    """

    def __init__(self, *, final_chorus_shift: int = 3, final_augmentation: float = 1.08):
        self.final_chorus_shift = int(final_chorus_shift)
        self.final_augmentation = float(final_augmentation)
        self._motifs: dict[str, PhraseMotif] = {}
        self.events: list[MotifApplication] = []
        if not 0.5 <= self.final_augmentation <= 1.5:
            raise ValueError("final_augmentation must be between 0.5 and 1.5")

    @staticmethod
    def fingerprint(phonemes: Sequence[str]) -> str:
        normalized = tuple(str(value).strip().casefold() for value in phonemes)
        payload = "\x1f".join(normalized).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    @property
    def motifs(self) -> tuple[PhraseMotif, ...]:
        return tuple(self._motifs.values())

    def apply(
        self,
        phonemes: Sequence[str],
        pitches: Sequence[int | float],
        durations: Sequence[int],
        *,
        role: str,
        root: int,
        scale: Sequence[int],
        low: int,
        high: int,
        grid_ticks: int = 60,
        enabled: bool = True,
    ) -> MotifApplication:
        """Store a new phrase or recall and transform an earlier matching phrase."""
        source_pitches = tuple(int(round(value)) for value in pitches)
        source_durations = tuple(int(value) for value in durations)
        if len(source_pitches) != len(source_durations):
            raise ValueError("motif pitch and duration counts must match")
        if not source_pitches:
            return MotifApplication((), (), False, "empty", "")
        if any(value <= 0 for value in source_durations):
            raise ValueError("motif durations must be positive")
        if grid_ticks < 1:
            raise ValueError("grid_ticks must be positive")

        phrase = tuple(str(value) for value in phonemes)
        if len(phrase) != len(source_pitches):
            raise ValueError("phoneme count must match motif note count")
        fingerprint = self.fingerprint(phrase)
        if not enabled:
            application = MotifApplication(
                source_pitches, source_durations, False, "disabled", fingerprint
            )
            self.events.append(application)
            return application

        motif = self._motifs.get(fingerprint)
        if motif is None:
            anchor = source_pitches[0]
            total = sum(source_durations)
            stored = PhraseMotif(
                fingerprint=fingerprint,
                intervals=tuple(pitch - anchor for pitch in source_pitches),
                duration_ratios=tuple(duration / total for duration in source_durations),
                source_role=str(role),
                source_phrase=phrase,
                source_anchor=anchor,
            )
            self._motifs[fingerprint] = stored
            application = MotifApplication(
                source_pitches, source_durations, False, "recorded", fingerprint
            )
            self.events.append(application)
            return application

        shift = (
            self.final_chorus_shift
            if str(role) == "final_chorus" and motif.source_role != "final_chorus"
            else 0
        )
        anchor = source_pitches[0] + shift
        pool = [
            pitch
            for pitch in range(int(low), int(high) + 1)
            if (pitch - int(root)) % 12 in {int(offset) % 12 for offset in scale}
        ]
        if not pool:
            pool = list(range(int(low), int(high) + 1))
        transformed_pitches = tuple(
            min(
                pool,
                key=lambda candidate: (
                    abs(candidate - (anchor + interval)),
                    abs(candidate - anchor),
                    candidate,
                ),
            )
            for interval in motif.intervals
        )
        transformed_total = sum(source_durations)
        if shift:
            transformed_total = max(
                len(source_durations) * grid_ticks,
                int(round((transformed_total * self.final_augmentation) / grid_ticks))
                * grid_ticks,
            )
        transformed_durations = self._fit_durations(
            motif.duration_ratios,
            transformed_total,
            grid_ticks,
            source_phrase=phrase,
        )
        relative_shape = tuple(
            pitch - transformed_pitches[0] for pitch in transformed_pitches
        )
        same_shape = relative_shape == motif.intervals
        transformation = (
            "transposed_augmented"
            if shift
            else "exact_return"
            if transformed_pitches[0] == motif.source_anchor and same_shape
            else "transposed_to_entry_register"
            if same_shape
            else "scale_adjusted_return"
        )
        # The phrase start is allowed to change with section register, but every
        # later note follows the stored interval relationships as closely as scale
        # and configured range permit.
        application = MotifApplication(
            transformed_pitches,
            transformed_durations,
            True,
            transformation,
            fingerprint,
        )
        self.events.append(application)
        return application

    @staticmethod
    def _fit_durations(
        ratios: Sequence[float],
        total_ticks: int,
        grid_ticks: int,
        *,
        source_phrase: Sequence[str],
    ) -> tuple[int, ...]:
        count = len(ratios)
        if count == 0:
            return ()
        units = max(count, int(round(total_ticks / grid_ticks)))
        weights = [max(0.0, float(value)) for value in ratios]
        weight_total = sum(weights) or float(count)
        ideals = [units * (value or (1.0 if weight_total == 0 else 0.0)) / weight_total
                  for value in weights]
        allocations = [max(1, int(value)) for value in ideals]
        while sum(allocations) > units:
            reducible = [
                index for index, value in enumerate(allocations) if value > 1
            ]
            if not reducible:
                break
            index = max(reducible, key=lambda item: allocations[item] - ideals[item])
            allocations[index] -= 1
        while sum(allocations) < units:
            index = max(
                range(count),
                key=lambda item: ideals[item] - allocations[item],
            )
            allocations[index] += 1
        for index, phoneme in enumerate(source_phrase):
            if phoneme == "っ":
                allocations[index] = 1
        # Restore the total after protecting gemination notes.
        difference = units - sum(allocations)
        while difference:
            if difference > 0:
                index = max(range(count), key=lambda item: ideals[item] - allocations[item])
                allocations[index] += 1
                difference -= 1
            else:
                reducible = [
                    index for index, value in enumerate(allocations)
                    if value > 1 and source_phrase[index] != "っ"
                ]
                if not reducible:
                    break
                index = max(reducible, key=lambda item: allocations[item] - ideals[item])
                allocations[index] -= 1
                difference += 1
        return tuple(value * grid_ticks for value in allocations)


__all__ = ["PhraseMotif", "MotifApplication", "PhraseMotifMemory"]
