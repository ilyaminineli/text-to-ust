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
class VibratoDirective:
    note_index: int
    length: int
    period: int
    depth: int
    fade_in: int
    fade_out: int
    shift: int = 0
    drift: int = 0

    def to_ustx(self) -> dict:
        return {
            "length": self.length,
            "period": self.period,
            "depth": self.depth,
            "in": self.fade_in,
            "out": self.fade_out,
            "shift": self.shift,
            "drift": self.drift,
            "vol_link": 0,
        }


@dataclass(frozen=True)
class ExpressionPlan:
    curves: tuple[ExpressionCurve, ...]
    vibrato: tuple[VibratoDirective, ...] = ()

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
        vibrato = self._plan_vibrato(score, notes_by_section)
        return ExpressionPlan((curve,), vibrato)

    def _plan_vibrato(self, score: Score, notes_by_section: dict[int, list]) -> tuple[VibratoDirective, ...]:
        """Give sustained vowel endings controlled, phrase-aware vibrato."""
        section_roles = {
            section.index: str(getattr(section, "role", "") or section.family)
            for section in score.sections
        }
        phrase_last: set[int] = set()
        section_last: set[int] = set()
        for notes in notes_by_section.values():
            ordered = sorted(notes, key=lambda note: (note.position, note.end_tick))
            if ordered:
                section_last.add(next(
                    index for index, note in enumerate(score.notes)
                    if note is ordered[-1]
                ))
            by_line: dict[int, list] = {}
            for note in ordered:
                by_line.setdefault(note.line_index, []).append(note)
            for line_notes in by_line.values():
                final_note = max(
                    line_notes, key=lambda note: (note.position, note.end_tick)
                )
                phrase_last.add(next(
                    index for index, note in enumerate(score.notes)
                    if note is final_note
                ))

        directives: list[VibratoDirective] = []
        for index, note in enumerate(score.notes):
            phoneme = str(note.phoneme).casefold()
            if phoneme == "っ" or phoneme in {"n", "m", "ん"}:
                continue
            vowel = phoneme.endswith(tuple("aeiou"))
            if not vowel or note.duration < 180:
                continue

            is_phrase_end = index in phrase_last
            is_section_end = index in section_last
            if not is_phrase_end and note.duration < 360:
                continue
            role = section_roles.get(note.section_index, "section")
            if is_phrase_end:
                depth = 34 if is_section_end else 27
                if role == "final_chorus":
                    depth += 8
                elif role == "chorus":
                    depth += 3
                length_factor = 0.62 if is_section_end else 0.48
            else:
                depth = 19
                length_factor = 0.35

            vibrato_length = min(
                note.duration,
                max(90, int(note.duration * length_factor)),
            )
            directives.append(
                VibratoDirective(
                    note_index=index,
                    length=vibrato_length,
                    period=160,
                    depth=min(55, depth),
                    fade_in=20 if is_phrase_end else 28,
                    fade_out=24 if is_phrase_end else 20,
                    shift=0,
                    drift=8 if role != "final_chorus" else 14,
                )
            )
        return tuple(directives)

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


__all__ = [
    "ExpressionCurve", "VibratoDirective", "ExpressionPlan",
    "VocalExpressionPlanner",
]
