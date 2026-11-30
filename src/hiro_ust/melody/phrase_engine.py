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
class FormSectionPlan:
    """One section's role and transition targets within the complete song form."""

    name: str
    family: str
    role: str
    form_index: int
    previous_family: str
    next_family: str
    transition_in: str
    transition_out: str
    register_shift: int
    entry_shift: float
    cadence_pitch_class: int
    cadence_strength: float


@dataclass(frozen=True)
class FormPlan:
    """Document-wide plan coordinating the order and return of song sections."""

    sections: tuple[FormSectionPlan, ...]


@dataclass(frozen=True)
class SectionPlan:
    """A shared melodic identity and developmental arc for one lyric section."""

    name: str
    family: str
    line_registers: tuple[int, ...]
    line_contours: tuple[str, ...]
    theme_intervals: tuple[int, ...] = ()
    cadence_strength: float = 0.96
    form_role: str = "section"
    form_index: int = 0
    previous_family: str = ""
    next_family: str = ""
    transition_in: str = "flow"
    transition_out: str = "flow"
    entry_shift: float = 0.0
    cadence_pitch_class: int | None = None


@dataclass(frozen=True)
class PhrasePlan:
    contour: str
    length: int
    register: int
    intervals: tuple[int, ...]
    word_boundaries: tuple[int, ...] = ()
    word_roles: tuple[str, ...] = ()
    cadence_strength: float = 0.65
    section_family: str = ""
    section_line_index: int = 0
    section_final: bool = False
    section_cadence_strength: float = 0.96
    transition_in: str = "flow"
    entry_shift: float = 0.0
    cadence_pitch_class: int | None = None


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
        self.section_themes: dict[str, tuple[int, ...]] = {}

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

        for _ in range(max(0, length - 1)):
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

    @staticmethod
    def _section_family(name: str) -> str:
        """Normalize common arrangement headings into stable melodic families."""
        compact = "".join(
            character for character in str(name).casefold() if character.isalnum()
        )
        if compact.startswith("prechorus") or compact.startswith("prehook"):
            return "pre_chorus"
        if "chorus" in compact or "refrain" in compact or "hook" in compact:
            return "chorus"
        if compact.startswith("verse"):
            return "verse"
        if "bridge" in compact or "middle8" in compact:
            return "bridge"
        if "intro" in compact or "opening" in compact:
            return "intro"
        if "outro" in compact or "ending" in compact or "coda" in compact:
            return "outro"
        if "interlude" in compact or "instrumental" in compact:
            return "interlude"
        return compact or "main"

    @staticmethod
    def _pitch_class_distance(first: int, second: int) -> int:
        distance = (int(first) - int(second)) % 12
        return min(distance, 12 - distance)

    def plan_form(
        self,
        sections: Sequence[tuple[str, Sequence[int]]],
        *,
        register: int,
        low: int,
        high: int,
        root: int,
        scale: Sequence[int],
    ) -> FormPlan:
        """Plan transitions and thematic returns across the complete lyric form."""
        normalized = [
            (str(name or "Main"), self._section_family(name), tuple(lengths))
            for name, lengths in sections
        ]
        families = [family for _, family, _ in normalized]
        chorus_indices = [
            index for index, family in enumerate(families) if family == "chorus"
        ]
        last_chorus = chorus_indices[-1] if chorus_indices else -1
        planned: list[FormSectionPlan] = []
        scale_offsets = tuple(int(value) for value in scale) or (0,)
        tonic_offset = scale_offsets[0]

        for index, (name, family, _) in enumerate(normalized):
            previous = families[index - 1] if index else ""
            following = families[index + 1] if index + 1 < len(families) else ""
            explicit_final = "final" in name.casefold()
            bridge_before_final = (
                index == last_chorus
                and any(value == "bridge" for value in families[:index])
            )
            is_final_chorus = (
                family == "chorus"
                and index == last_chorus
                and (
                    explicit_final
                    or bridge_before_final
                    or len(chorus_indices) > 1
                    or index == len(families) - 1
                )
            )
            role = "final_chorus" if is_final_chorus else family

            if previous == "bridge" and family == "chorus":
                transition_in = "return"
            elif family == "chorus" and previous in {"verse", "pre_chorus"}:
                transition_in = "lift"
            elif family == "pre_chorus":
                transition_in = "build"
            elif family == "bridge":
                transition_in = "contrast"
            elif previous == "chorus" and family == "verse":
                transition_in = "release"
            elif family == "outro":
                transition_in = "resolve"
            else:
                transition_in = "flow"

            if not following:
                transition_out = "resolve"
            elif following == "chorus":
                transition_out = "set_up_chorus"
            elif following == "pre_chorus":
                transition_out = "build"
            elif following == "bridge":
                transition_out = "contrast"
            elif family == "chorus" and following == "verse":
                transition_out = "release"
            elif family == "bridge" and following == "chorus":
                transition_out = "prepare_return"
            else:
                transition_out = "flow"

            family_register_shift = {
                "verse": 0,
                "pre_chorus": 1,
                "chorus": 0,
                "bridge": -1,
                "intro": -1,
                "outro": -1,
                "interlude": -1,
            }
            register_shift = family_register_shift.get(family, 0)
            if is_final_chorus:
                register_shift += 3
            elif transition_in == "return":
                register_shift += 1
            register_shift = max(
                int(low) - int(register),
                min(int(high) - int(register), register_shift),
            )

            if transition_in == "lift":
                entry_shift = 1.5
            elif transition_in == "return":
                entry_shift = 2.5
            elif transition_in == "build":
                entry_shift = 0.75
            elif transition_in == "contrast":
                entry_shift = -2.0
            elif transition_in == "release":
                entry_shift = -1.5
            elif transition_in == "resolve":
                entry_shift = -1.0
            else:
                entry_shift = 0.0

            # Open scale tones prepare transitions; only the final section
            # closes on tonic.
            if not following:
                cadence_degree = 0
                cadence_strength = 0.99
            elif following in {"chorus", "pre_chorus"}:
                cadence_degree = 7
                cadence_strength = 0.9
            elif following == "bridge":
                cadence_degree = 5
                cadence_strength = 0.84
            elif following == "outro":
                cadence_degree = 0
                cadence_strength = 0.92
            else:
                cadence_degree = 7
                cadence_strength = 0.82

            desired_offset = tonic_offset + cadence_degree
            cadence_offset = min(
                scale_offsets,
                key=lambda value: self._pitch_class_distance(value, desired_offset),
            )
            planned.append(
                FormSectionPlan(
                    name=name,
                    family=family,
                    role=role,
                    form_index=index,
                    previous_family=previous,
                    next_family=following,
                    transition_in=transition_in,
                    transition_out=transition_out,
                    register_shift=register_shift,
                    entry_shift=entry_shift,
                    cadence_pitch_class=(int(root) + cadence_offset) % 12,
                    cadence_strength=cadence_strength,
                )
            )
        return FormPlan(sections=tuple(planned))

    def plan_section(
        self,
        name: str,
        line_lengths: Sequence[int],
        register: int,
        low: int,
        high: int,
        form_context: FormSectionPlan | None = None,
    ) -> SectionPlan:
        """Create a multi-line register, contour, and motif identity for a section."""
        family = (
            form_context.family if form_context is not None
            else self._section_family(name)
        )
        lengths = tuple(max(1, int(value)) for value in line_lengths)
        line_count = len(lengths)
        register_offsets = {
            "verse": -2.0, "chorus": 4.0, "pre_chorus": 0.0,
            "bridge": -4.0, "intro": -3.0, "outro": -2.0,
            "interlude": -1.0, "main": 0.0,
        }
        contour_patterns = {
            "verse": ("rise", "arch", "wave", "fall"),
            "chorus": ("arch", "rise", "arch", "fall"),
            "pre_chorus": ("rise", "late_peak", "rise", "late_peak"),
            "bridge": ("fall", "wave", "rise"),
            "intro": ("arch", "rise"), "outro": ("fall", "fall"),
            "interlude": ("wave", "arch"),
        }
        pattern = contour_patterns.get(family, ("arch", "wave", "arch", "fall"))
        if form_context is not None and form_context.role == "final_chorus":
            pattern = ("arch", "rise", "late_peak", "arch")
        registers: list[int] = []
        contours: list[str] = []
        for index in range(line_count):
            progress = index / max(1, line_count - 1)
            if family == "verse":
                development = -1.5 + 3.0 * progress
            elif family == "chorus":
                development = 0.5 + 1.8 * math.sin(math.pi * progress)
            elif family == "pre_chorus":
                development = -2.0 + 4.0 * progress
            elif family == "bridge":
                development = -0.75 + 0.9 * math.sin(2 * math.pi * progress)
            elif family == "intro":
                development = -0.5 + progress
            elif family == "outro":
                development = -2.0 * progress
            elif family == "interlude":
                development = 0.75 * math.sin(math.pi * progress)
            else:
                development = 0.8 * math.sin(math.pi * progress)
            target = int(round(
                register
                + (form_context.register_shift if form_context is not None else 0)
                + register_offsets.get(family, 0.0)
                + development
            ))
            registers.append(max(int(low), min(int(high), target)))
            pattern_position = (
                len(pattern) // 2
                if line_count == 1
                else int(round(progress * (len(pattern) - 1)))
            )
            contours.append(pattern[pattern_position])

        if contours and form_context is not None:
            if form_context.transition_out == "set_up_chorus":
                contours[-1] = "late_peak"
            elif form_context.transition_out == "contrast":
                contours[-1] = "fall"
            if form_context.transition_in == "return":
                contours[0] = "arch"

        theme: tuple[int, ...] = ()
        if self.use_motifs:
            theme = self.section_themes.get(family, ())
            if not theme:
                average_length = (
                    sum(lengths) / len(lengths) if lengths else 9.0
                )
                theme_length = max(5, min(12, int(round(average_length))))
                theme = self._motif(theme_length)
                if theme:
                    self.section_themes[family] = theme

        return SectionPlan(
            name=str(name or "Main"),
            family=family,
            line_registers=tuple(registers),
            line_contours=tuple(contours),
            theme_intervals=theme,
            form_role=form_context.role if form_context is not None else "section",
            form_index=form_context.form_index if form_context is not None else 0,
            previous_family=(
                form_context.previous_family if form_context is not None else ""
            ),
            next_family=form_context.next_family if form_context is not None else "",
            transition_in=(
                form_context.transition_in if form_context is not None else "flow"
            ),
            transition_out=(
                form_context.transition_out if form_context is not None else "flow"
            ),
            entry_shift=form_context.entry_shift if form_context is not None else 0.0,
            cadence_pitch_class=(
                form_context.cadence_pitch_class if form_context is not None else None
            ),
            cadence_strength=(
                form_context.cadence_strength if form_context is not None else 0.96
            ),
        )

    def plan_phrase(
        self,
        length: int,
        register: int,
        contour_bias: float = 0.0,
        *,
        word_boundaries: Sequence[int] = (),
        word_roles: Sequence[str] = (),
        cadence_strength: float = 0.65,
        section_plan: SectionPlan | None = None,
        section_line_index: int = 0,
        section_final: bool = False,
        section_cadence_strength: float = 0.96,
    ) -> PhrasePlan:
        """Plan one complete lyric line inside its section-level musical arc."""
        length = max(1, int(length))
        section_index = max(0, int(section_line_index))
        if section_plan is not None:
            if section_plan.line_registers:
                section_index = min(section_index, len(section_plan.line_registers) - 1)
                register = section_plan.line_registers[section_index]
            if section_plan.line_contours:
                contour = section_plan.line_contours[
                    min(section_index, len(section_plan.line_contours) - 1)
                ]
            else:
                contour = self._choose_contour(contour_bias)
        else:
            contour = self._choose_contour(contour_bias)
        boundaries = tuple(
            sorted({int(index) for index in word_boundaries if 0 < int(index) < length})
        )
        supplied_roles = list(word_roles)
        roles = tuple(
            supplied_roles[i] if i < len(supplied_roles) else "neutral"
            for i in range(len(boundaries))
        )

        reusable = [motif for motif in self.motifs if motif]
        if self.use_motifs and section_plan is not None and section_plan.theme_intervals:
            source = section_plan.theme_intervals
            theme_offset = (section_index * 2) % len(source)
            intervals = tuple(
                source[(i + theme_offset) % len(source)]
                for i in range(length - 1)
            )
        elif (
            self.use_motifs
            and reusable
            and self.rng.random() < self.policy.motif_probability
        ):
            source = self.rng.choice(reusable)
            intervals = tuple(source[i % len(source)] for i in range(length - 1))
        else:
            intervals = self._motif(length)

        # A motif represents the full line contour, not an isolated word.
        if self.use_motifs and intervals and intervals not in self.motifs:
            self.motifs.append(intervals)
            self.motifs = self.motifs[-12:]

        return PhrasePlan(
            contour=contour,
            length=length,
            register=int(register),
            intervals=intervals,
            word_boundaries=boundaries,
            word_roles=roles,
            cadence_strength=max(0.0, min(1.0, float(cadence_strength))),
            section_family=section_plan.family if section_plan is not None else "",
            section_line_index=section_index,
            section_final=bool(section_final),
            section_cadence_strength=(
                section_plan.cadence_strength
                if section_plan is not None
                else max(0.0, min(1.0, float(section_cadence_strength)))
            ),
            transition_in=(
                section_plan.transition_in if section_plan is not None else "flow"
            ),
            entry_shift=section_plan.entry_shift if section_plan is not None else 0.0,
            cadence_pitch_class=(
                section_plan.cadence_pitch_class if section_plan is not None else None
            ),
        )

    def render_phrase(
        self,
        plan: PhrasePlan,
        *,
        root: int,
        scale: Sequence[int],
        low: int,
        high: int,
    ) -> list[int]:
        """Render a complete line as one contour with word-level articulation cues."""
        pool = self._scale_notes(root, scale, low, high)
        if not pool:
            result = [root] * plan.length
            self.history.extend(result)
            return result

        # Connect consecutive lines gently: retain the intended register while
        # allowing the next phrase to grow out of the previous line's ending.
        start_target = float(plan.register)
        if self.history:
            start_target = 0.78 * start_target + 0.22 * self.history[-1]
            start_target += plan.entry_shift
        current = min(pool, key=lambda note: abs(note - start_target))
        result: list[int] = []
        roles_at = {
            boundary: role
            for boundary, role in zip(plan.word_boundaries, plan.word_roles)
        }
        normal_limit = max(1, int(self.policy.max_step_interval))
        large_limit = max(normal_limit, int(self.policy.max_large_interval))

        for i in range(plan.length):
            if i == 0:
                result.append(current)
                continue

            contour_position = self._contour(plan.contour, i, plan.length)
            target = plan.register + (contour_position - 0.5) * 10

            # Re-attacks at content-word boundaries receive a restrained lift.
            # Japanese particles/auxiliaries sit lower so grammar remains attached
            # to the preceding content word rather than sounding like a new peak.
            role = roles_at.get(i)
            if role == "content":
                target += 0.9
            elif role == "function":
                target -= 0.55
            elif i + 1 in roles_at:
                target -= 0.2

            desired = current + plan.intervals[i - 1]
            planned_interval = abs(plan.intervals[i - 1])
            max_interval = (
                large_limit if planned_interval > normal_limit else normal_limit
            )
            allowed = [
                note for note in pool if abs(note - current) <= max_interval
            ]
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

        # Ordinary line endings should not all close as strongly as section ends.
        if plan.section_final:
            self._resolve_section_cadence(
                result, pool, root=root, scale=scale, register=plan.register,
                strength=plan.section_cadence_strength,
                max_interval=max(large_limit, 7),
                target_pitch_class=plan.cadence_pitch_class,
            )
        elif len(result) >= 2:
            line_strength = plan.cadence_strength * (
                0.4 if plan.section_family else 1.0
            )
            if self.rng.random() < line_strength:
                tonic_pc = (int(root) + int(scale[0])) % 12
                final_interval = (
                    large_limit
                    if plan.intervals and abs(plan.intervals[-1]) > normal_limit
                    else normal_limit
                )
                cadence = [
                    note for note in pool
                    if note % 12 == tonic_pc
                    and abs(note - result[-2]) <= final_interval
                ]
                if cadence:
                    result[-1] = min(cadence, key=lambda note: abs(note - result[-2]))

        self.history.extend(result)
        return result

    def _resolve_section_cadence(
        self,
        result: list[int],
        pool: Sequence[int],
        *,
        root: int,
        scale: Sequence[int],
        register: int,
        strength: float,
        max_interval: int,
        target_pitch_class: int | None = None,
    ) -> None:
        """Land on a planned scale tone to close or lead into the next section."""
        if len(result) < 2 or self.rng.random() >= max(0.0, min(1.0, strength)):
            return
        target_pc = (
            (int(root) + int(scale[0])) % 12
            if target_pitch_class is None
            else int(target_pitch_class) % 12
        )
        candidates = [note for note in pool if note % 12 == target_pc]
        if not candidates:
            return
        previous = result[-2]
        nearby = [note for note in candidates if abs(note - previous) <= max_interval]
        if nearby:
            candidates = nearby
        target = float(register) - 1.0
        result[-1] = min(
            candidates,
            key=lambda note: abs(note - target) + 0.35 * abs(note - previous),
        )

    def render_stepwise(
        self,
        length: int,
        *,
        root: int,
        scale: Sequence[int],
        low: int,
        high: int,
        register: int,
        word_boundaries: Sequence[int] = (),
        word_roles: Sequence[str] = (),
        section_final: bool = False,
        section_cadence_strength: float = 0.96,
        section_cadence_pitch_class: int | None = None,
        entry_shift: float = 0.0,
    ) -> list[int]:
        """Generate one line note-by-note while honoring its word boundaries."""
        if length <= 0:
            return []
        pool = self._scale_notes(root, scale, low, high)
        if not pool:
            fallback = max(low, min(high, int(root)))
            return [fallback] * length

        start_target = float(register) + float(entry_shift)
        if self.history:
            start_target = 0.78 * start_target + 0.22 * self.history[-1]
        index = min(range(len(pool)), key=lambda i: abs(pool[i] - start_target))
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

        roles_at = {
            int(boundary): role
            for boundary, role in zip(word_boundaries, word_roles)
            if 0 < int(boundary) < length
        }

        for note_index in range(1, length):
            current = pool[index]
            category = self.rng.choices(
                ("repeat", "step", "leap"),
                weights=category_weights,
                k=1,
            )[0]
            if category == "repeat" and note_index not in roles_at:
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
            if note_index in roles_at:
                role = roles_at[note_index]
                boundary_target = current + (
                    0.9 if role == "content" else -0.55 if role == "function" else 0
                )
            else:
                boundary_target = float(current)
            if candidates:
                temperature = max(0.5, float(self.policy.temperature))
                weights = [
                    math.exp(
                        -(
                            0.75 * abs(note - current)
                            + 0.65 * abs(note - boundary_target)
                        )
                        / temperature
                    )
                    for note in candidates
                ]
                chosen = self.rng.choices(candidates, weights=weights, k=1)[0]
                index = pool.index(chosen)
            result.append(pool[index])

        if section_final:
            self._resolve_section_cadence(
                result, pool, root=root, scale=scale, register=register,
                strength=section_cadence_strength,
                max_interval=max(large_limit, 7),
                target_pitch_class=section_cadence_pitch_class,
            )
        self.history.extend(result)
        return result


__all__ = [
    "MelodyPolicy", "PhraseMelodyEngine", "PhrasePlan", "SectionPlan",
    "FormPlan", "FormSectionPlan",
]
