"""Phrase- and section-aware vocal expression planning."""
from __future__ import annotations

from dataclasses import dataclass

from hiro_ust.score.models import Score


@dataclass(frozen=True)
class ExpressionCurve:
    abbr: str
    xs: tuple[int, ...]
    ys: tuple[int, ...]

    def __post_init__(self) -> None:
        if len(self.xs) != len(self.ys):
            raise ValueError("expression curve xs and ys must have equal lengths")
        if any(x < 0 for x in self.xs):
            raise ValueError("expression curve positions cannot be negative")
        if any(right <= left for left, right in zip(self.xs, self.xs[1:])):
            raise ValueError("expression curve positions must be strictly increasing")

    def to_ustx(self) -> dict:
        return {
            "abbr": self.abbr,
            "xs": list(self.xs),
            "ys": list(self.ys),
        }


@dataclass(frozen=True)
class ExpressionPlan:
    curves: tuple[ExpressionCurve, ...]

    def to_ustx(self) -> list[dict]:
        return [curve.to_ustx() for curve in self.curves]


class VocalExpressionPlanner:
    """Create conservative dynamics automation from song form and phrase shape."""

    ROLE_LEVELS = {
        "intro": -8,
        "verse": -6,
        "pre_chorus": -2,
        "chorus": 3,
        "final_chorus": 6,
        "bridge": -5,
        "interlude": -4,
        "outro": -9,
        "section": -3,
        "main": -3,
    }

    def __init__(
        self,
        *,
        minimum: int = -24,
        maximum: int = 12,
        phrase_peak: int = 1,
        word_accent: int = 2,
        final_release: int = -3,
    ) -> None:
        self.minimum = int(minimum)
        self.maximum = int(maximum)
        self.phrase_peak = int(phrase_peak)
        self.word_accent = int(word_accent)
        self.final_release = int(final_release)
        if self.minimum > self.maximum:
            raise ValueError("expression minimum exceeds maximum")

    def plan(self, score: Score) -> ExpressionPlan:
        """Return a part-level dyn curve with phrase arcs and section contrast."""
        if not score.notes:
            return ExpressionPlan(())

        points: dict[int, int] = {}
        notes_by_section: dict[int, list] = {}
        for note in score.notes:
            notes_by_section.setdefault(note.section_index, []).append(note)

        sections = score.sections or []
        if not sections:
            sections = [
                type(
                    "DefaultSection",
                    (),
                    {
                        "index": 0,
                        "start_tick": min(n.position for n in score.notes),
                        "end_tick": score.duration_ticks,
                        "family": "main",
                        "role": "main",
                    },
                )()
            ]

        for section in sections:
            section_notes = sorted(
                notes_by_section.get(section.index, ()),
                key=lambda note: (note.position, note.end_tick),
            )
            if not section_notes:
                continue

            role = str(getattr(section, "role", "") or "")
            if role == "section":
                role = section.family
            base = self.ROLE_LEVELS.get(
                role, self.ROLE_LEVELS.get(section.family, -3)
            )
            self._put(points, section.start_tick, base - 2)
            self._put(points, section.end_tick, base + self.final_release)

            lines: dict[int, list] = {}
            for note in section_notes:
                lines.setdefault(note.line_index, []).append(note)

            for line_notes in lines.values():
                line_notes.sort(key=lambda note: (note.position, note.end_tick))
                start = line_notes[0].position
                end = line_notes[-1].end_tick
                midpoint = start + max(0, end - start) // 2
                self._put(points, start, base - 1)
                if midpoint > start and midpoint < end:
                    self._put(points, midpoint, base + self.phrase_peak)
                self._put(points, end, base - 1)

                for note in line_notes:
                    if note.accent:
                        self._put(
                            points,
                            note.position,
                            base + self.word_accent,
                            prefer_high=True,
                        )

            # The section release is deliberately the final value at its end,
            # even when the last phrase also ends at this tick.
            self._put(points, section.end_tick, base + self.final_release)

        ordered = sorted(points.items())
        if not ordered:
            return ExpressionPlan(())
        curve = ExpressionCurve(
            abbr="dyn",
            xs=tuple(position for position, _ in ordered),
            ys=tuple(value for _, value in ordered),
        )
        return ExpressionPlan((curve,))

    def _put(
        self,
        points: dict[int, int],
        position: int,
        value: int,
        *,
        prefer_high: bool = False,
    ) -> None:
        position = int(position)
        value = max(self.minimum, min(self.maximum, int(value)))
        if position in points:
            value = max(points[position], value) if prefer_high else value
        points[position] = value


__all__ = ["ExpressionCurve", "ExpressionPlan", "VocalExpressionPlanner"]
