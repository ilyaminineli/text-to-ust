"""Phrase-first procedural melody engine.

The engine separates musical planning from note rendering:
1. choose a phrase contour;
2. build a small motif in scale degrees;
3. repeat/transform motifs;
4. resolve phrase endings;
5. expose note targets to the USTX writer.

This is intentionally deterministic for a given seed.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Sequence


@dataclass(frozen=True)
class MelodyPolicy:
    step_probability: float = 0.62
    repeat_probability: float = 0.12
    leap_probability: float = 0.16
    max_step_interval: int = 4
    max_large_interval: int = 5
    temperature: float = 0.48
    motif_probability: float = 0.45
    cadence_strength: float = 0.9
    contour_strength: float = 0.7
    syncopation: float = 0.15


@dataclass(frozen=True)
class PhrasePlan:
    contour: str
    length: int
    register: int
    intervals: tuple[int, ...]


class PhraseMelodyEngine:
    CONTOURS = ("arch", "rise", "fall", "wave", "late_peak")

    def __init__(
        self,
        seed: int = 1234,
        policy: MelodyPolicy | None = None,
        use_motifs: bool = True,
    ):
        self.rng = random.Random(seed)
        self.policy = policy or MelodyPolicy()
        self.use_motifs = bool(use_motifs)
        self.history: list[int] = []
        self.motifs: list[tuple[int, ...]] = []

    @staticmethod
    def _scale_notes(root: int, scale: Sequence[int], low: int, high: int) -> list[int]:
        """Build MIDI notes from scale offsets relative to the configured root."""
        notes = set()
        for interval in scale:
            anchor = int(root) + int(interval)
            for octave in range(-11, 12):
                note = anchor + 12 * octave
                if low <= note <= high:
                    notes.add(note)
        return sorted(notes)

    def _choose_contour(self, bias: float = 0.0) -> str:
        weights = {c: 1.0 for c in self.CONTOURS}
        if bias > 0:
            weights["rise"] += min(2.5, bias)
        if bias < 0:
            weights["fall"] += min(2.5, -bias)
        total = sum(weights.values())
        x = self.rng.random() * total
        for contour, weight in weights.items():
            x -= weight
            if x <= 0:
                return contour
        return "arch"

    def _contour(self, contour: str, i: int, length: int) -> float:
        x = i / max(1, length - 1)
        if contour == "rise":
            return x
        if contour == "fall":
            return 1 - x
        if contour == "wave":
            return 0.5 + 0.5 * math.sin(2 * math.pi * x - math.pi / 2)
        if contour == "late_peak":
            return math.sin(math.pi * (0.2 + 0.8 * x))
        return math.sin(math.pi * x)

    def _motif(self, length: int) -> tuple[int, ...]:
        steps = []
        repeat_weight = max(0.0, self.policy.repeat_probability)
        step_weight = max(0.0, self.policy.step_probability)
        leap_weight = max(0.0, self.policy.leap_probability)
        total_weight = repeat_weight + step_weight + leap_weight
        if total_weight <= 0:
            repeat_weight, step_weight, leap_weight = 0.12, 0.62, 0.16
            total_weight = repeat_weight + step_weight + leap_weight

        normal_limit = max(1, int(self.policy.max_step_interval))
        large_limit = max(normal_limit, int(self.policy.max_large_interval))
        normal_intervals = [
            interval
            for magnitude in range(1, normal_limit + 1)
            for interval in (-magnitude, magnitude)
        ]
        normal_weights = [
            float(normal_limit + 1 - abs(interval))
            for interval in normal_intervals
        ]
        large_intervals = [
            interval
            for magnitude in range(normal_limit + 1, large_limit + 1)
            for interval in (-magnitude, magnitude)
        ]

        for _ in range(max(1, length - 1)):
            choice = self.rng.random() * total_weight
            if choice < repeat_weight:
                step = 0
            elif choice < repeat_weight + step_weight or not large_intervals:
                step = self.rng.choices(
                    normal_intervals, weights=normal_weights, k=1
                )[0]
            else:
                step = self.rng.choice(large_intervals)
            steps.append(step)
        return tuple(steps)

    def plan_phrase(
        self, length: int, register: int, contour_bias: float = 0.0
    ) -> PhrasePlan:
        length = max(2, int(length))
        contour = self._choose_contour(contour_bias)
        if (
            self.use_motifs
            and self.motifs
            and self.rng.random() < self.policy.motif_probability
        ):
            source = self.rng.choice(self.motifs)
            if len(source) == length - 1:
                intervals = source
            else:
                intervals = tuple(source[i % len(source)] for i in range(length - 1))
        else:
            intervals = self._motif(length)
        if self.use_motifs and intervals not in self.motifs:
            self.motifs.append(intervals)
            self.motifs = self.motifs[-12:]
        return PhrasePlan(contour, length, int(register), intervals)

    def render_phrase(
        self,
        plan: PhrasePlan,
        *,
        root: int,
        scale: Sequence[int],
        low: int,
        high: int,
    ) -> list[int]:
        pool = self._scale_notes(root, scale, low, high)
        if not pool:
            return [root] * plan.length

        current = min(pool, key=lambda n: abs(n - plan.register))
        result = []
        for i in range(plan.length):
            if i == 0:
                result.append(current)
                continue
            target = (
                plan.register + (self._contour(plan.contour, i, plan.length) - 0.5) * 10
            )
            desired = current + plan.intervals[i - 1]
            normal_limit = max(1, int(self.policy.max_step_interval))
            large_limit = max(normal_limit, int(self.policy.max_large_interval))
            max_interval = (
                large_limit
                if abs(plan.intervals[i - 1]) > normal_limit
                else normal_limit
            )
            allowed = [note for note in pool if abs(note - current) <= max_interval]
            if not allowed:
                allowed = [current]
            scored = sorted(
                (
                    abs(note - target) + 0.55 * abs(note - desired),
                    note,
                )
                for note in allowed
            )
            window = scored[: min(7, len(scored))]
            temperature = max(0.05, float(self.policy.temperature))
            weights = [
                math.exp((window[0][0] - score) / temperature)
                for score, _ in window
            ]
            current = self.rng.choices(
                [note for _, note in window],
                weights=weights,
                k=1,
            )[0]
            result.append(current)

        # Cadence: favor the tonic without breaking the selected leap limit.
        tonic_pc = (int(root) + int(scale[0])) % 12
        normal_limit = max(1, int(self.policy.max_step_interval))
        large_limit = max(normal_limit, int(self.policy.max_large_interval))
        final_interval = (
            large_limit
            if plan.intervals[-1] and abs(plan.intervals[-1]) > normal_limit
            else normal_limit
        )
        cadence = [
            note
            for note in pool
            if note % 12 == tonic_pc and abs(note - result[-2]) <= final_interval
        ]
        if cadence:
            result[-1] = min(cadence, key=lambda n: abs(n - result[-2]))
        self.history.extend(result)
        return result

    def render_stepwise(
        self,
        length: int,
        *,
        root: int,
        scale: Sequence[int],
        low: int,
        high: int,
        register: int,
    ) -> list[int]:
        """Generate a note-by-note melody without phrase contours or motif reuse."""
        if length <= 0:
            return []
        pool = self._scale_notes(root, scale, low, high)
        if not pool:
            fallback = max(low, min(high, int(root)))
            return [fallback] * length

        index = min(range(len(pool)), key=lambda i: abs(pool[i] - register))
        result = [pool[index]]
        normal_limit = max(1, int(self.policy.max_step_interval))
        large_limit = max(normal_limit, int(self.policy.max_large_interval))
        category_weights = (
            max(0.0, self.policy.repeat_probability),
            max(0.0, self.policy.step_probability),
            max(0.0, self.policy.leap_probability),
        )
        if not any(category_weights):
            category_weights = (0.12, 0.72, 0.16)

        for _ in range(1, length):
            current = pool[index]
            category = self.rng.choices(
                ("repeat", "step", "leap"),
                weights=category_weights,
                k=1,
            )[0]
            if category == "repeat":
                result.append(current)
                continue

            if category == "leap":
                candidates = [
                    note
                    for note in pool
                    if normal_limit < abs(note - current) <= large_limit
                ]
            else:
                candidates = [
                    note
                    for note in pool
                    if 0 < abs(note - current) <= normal_limit
                ]
            if not candidates and category == "leap":
                candidates = [
                    note
                    for note in pool
                    if 0 < abs(note - current) <= normal_limit
                ]
            if candidates:
                temperature = max(0.05, float(self.policy.temperature))
                weights = [
                    math.exp(-abs(note - current) / temperature)
                    for note in candidates
                ]
                chosen = self.rng.choices(candidates, weights=weights, k=1)[0]
                index = pool.index(chosen)
            result.append(pool[index])
        self.history.extend(result)
        return result


__all__ = ["MelodyPolicy", "PhraseMelodyEngine", "PhrasePlan"]
