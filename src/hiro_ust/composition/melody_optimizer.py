"""Whole-phrase pitch optimization with range, leap and harmony constraints.

The existing phrase engine supplies the musical intent. This module chooses
nearby scale pitches that improve tessitura, voice-leading and optional chord
alignment without discarding the generated contour.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class MelodyOptimizationResult:
    pitches: tuple[int, ...]
    solver: str
    objective: int | None = None


class MelodyConstraintOptimizer:
    """Optimize a generated pitch contour rather than inventing it from scratch."""

    def __init__(
        self,
        *,
        seed: int = 1234,
        max_time_seconds: float = 0.5,
        pitch_deviation_weight: int = 3,
        interval_deviation_weight: int = 1,
        leap_penalty_weight: int = 2,
        chord_tone_weight: int = 3,
        tessitura_weight: int = 3,
        extreme_note_weight: int = 1,
    ) -> None:
        self.seed = int(seed)
        self.max_time_seconds = float(max_time_seconds)
        self.pitch_deviation_weight = int(pitch_deviation_weight)
        self.interval_deviation_weight = int(interval_deviation_weight)
        self.leap_penalty_weight = int(leap_penalty_weight)
        self.chord_tone_weight = int(chord_tone_weight)
        self.tessitura_weight = int(tessitura_weight)
        self.extreme_note_weight = int(extreme_note_weight)
        if self.max_time_seconds <= 0:
            raise ValueError("max_time_seconds must be positive")
        if min(
            self.pitch_deviation_weight,
            self.interval_deviation_weight,
            self.leap_penalty_weight,
            self.chord_tone_weight,
            self.tessitura_weight,
            self.extreme_note_weight,
        ) < 0:
            raise ValueError("optimization weights cannot be negative")

    @staticmethod
    def _candidate_pool(
        root: int, scale: Sequence[int], low: int, high: int
    ) -> list[int]:
        offsets = {int(value) % 12 for value in scale}
        return [
            note for note in range(int(low), int(high) + 1)
            if (note - int(root)) % 12 in offsets
        ]

    @staticmethod
    def _chord_pitch_classes(harmony_plan, tick: int) -> set[int]:
        if harmony_plan is None:
            return set()
        event = harmony_plan.chord_at(int(tick))
        if event is None:
            return set()
        return set(event.pitch_classes)

    def optimize(
        self,
        target_pitches: Sequence[int | float],
        positions: Sequence[int],
        *,
        root: int,
        scale: Sequence[int],
        profile,
        harmony_plan=None,
        accent_indices: Sequence[int] = (),
        cadence_pitch_class: int | None = None,
        climax: bool = False,
    ) -> MelodyOptimizationResult:
        """Return a scale-constrained contour close to the input pitch sequence.

        A section cadence, when supplied and available in the pitch pool, becomes
        a hard final-note constraint. Harmony and tessitura are soft preferences.
        """
        targets = tuple(int(round(pitch)) for pitch in target_pitches)
        ticks = tuple(int(value) for value in positions)
        if len(targets) != len(ticks):
            raise ValueError("target_pitches and positions must have equal lengths")
        if not targets:
            return MelodyOptimizationResult((), "empty", 0)
        if any(tick < 0 for tick in ticks):
            raise ValueError("note positions cannot be negative")
        if any(right < left for left, right in zip(ticks, ticks[1:])):
            raise ValueError("note positions must be ordered")

        pool = self._candidate_pool(
            root, scale, profile.absolute_low, profile.absolute_high
        )
        if not pool:
            clamped = tuple(
                max(profile.absolute_low, min(profile.absolute_high, pitch))
                for pitch in targets
            )
            return MelodyOptimizationResult(clamped, "range-fallback", None)

        domains = [list(pool) for _ in targets]
        if cadence_pitch_class is not None:
            cadence_pool = [
                pitch for pitch in domains[-1]
                if pitch % 12 == int(cadence_pitch_class) % 12
            ]
            if cadence_pool:
                domains[-1] = cadence_pool

        accents = {int(index) for index in accent_indices}
        if any(index < 0 or index >= len(targets) for index in accents):
            raise ValueError("accent index is outside the phrase")

        chord_context = [
            self._chord_pitch_classes(harmony_plan, tick) for tick in ticks
        ]
        comfort_weight = max(1, self.tessitura_weight - 1) if climax else self.tessitura_weight

        solved = self._solve_cp_sat(
            targets,
            domains,
            profile,
            chord_context,
            accents,
            comfort_weight,
        )
        if solved is not None:
            return MelodyOptimizationResult(
                tuple(solved[0]), "ortools-cp-sat", int(solved[1])
            )

        fallback = self._solve_dynamic_programming(
            targets,
            domains,
            profile,
            chord_context,
            accents,
            comfort_weight,
        )
        return MelodyOptimizationResult(tuple(fallback), "dynamic-programming", None)

    def _note_cost(
        self,
        pitch: int,
        target: int,
        index: int,
        profile,
        chord_context: Sequence[set[int]],
        accents: set[int],
        comfort_weight: int,
    ) -> int:
        cost = self.pitch_deviation_weight * abs(pitch - target)
        comfort_gap = max(
            0, profile.comfortable_low - pitch
        ) + max(0, pitch - profile.comfortable_high)
        cost += comfort_weight * comfort_gap
        if pitch in (profile.absolute_low, profile.absolute_high):
            cost += self.extreme_note_weight
        if chord_context[index] and pitch % 12 in chord_context[index]:
            weight = self.chord_tone_weight * (2 if index in accents else 1)
            cost -= weight
        return int(cost)

    def _edge_cost(self, previous: int, current: int, target_interval: int, profile) -> int:
        interval = current - previous
        deviation = abs(interval - target_interval)
        excess = max(0, abs(interval) - profile.preferred_leap)
        repeated_extreme = (
            2
            if previous in (profile.absolute_low, profile.absolute_high)
            and current in (profile.absolute_low, profile.absolute_high)
            else 0
        )
        return (
            self.interval_deviation_weight * deviation
            + self.leap_penalty_weight * excess
            + repeated_extreme
        )

    def _solve_cp_sat(
        self,
        targets: Sequence[int],
        domains: Sequence[Sequence[int]],
        profile,
        chord_context: Sequence[set[int]],
        accents: set[int],
        comfort_weight: int,
    ) -> tuple[list[int], int] | None:
        try:
            from ortools.sat.python import cp_model
        except ImportError:
            return None

        model = cp_model.CpModel()
        variables = []
        extreme_flags = []
        objective = []

        for index, (target, domain) in enumerate(zip(targets, domains)):
            variable = model.NewIntVarFromDomain(
                cp_model.Domain.FromValues(list(domain)), f"pitch_{index}"
            )
            variables.append(variable)

            deviation = model.NewIntVar(0, 127, f"pitch_deviation_{index}")
            model.AddAbsEquality(deviation, variable - int(target))
            objective.append(self.pitch_deviation_weight * deviation)

            below = model.NewIntVar(0, 127, f"below_tessitura_{index}")
            above = model.NewIntVar(0, 127, f"above_tessitura_{index}")
            model.AddMaxEquality(
                below, [int(profile.comfortable_low) - variable, 0]
            )
            model.AddMaxEquality(
                above, [variable - int(profile.comfortable_high), 0]
            )
            objective.extend(
                (comfort_weight * below, comfort_weight * above)
            )

            extreme = model.NewBoolVar(f"extreme_note_{index}")
            is_low = model.NewBoolVar(f"absolute_low_{index}")
            is_high = model.NewBoolVar(f"absolute_high_{index}")
            model.Add(variable == profile.absolute_low).OnlyEnforceIf(is_low)
            model.Add(variable != profile.absolute_low).OnlyEnforceIf(is_low.Not())
            model.Add(variable == profile.absolute_high).OnlyEnforceIf(is_high)
            model.Add(variable != profile.absolute_high).OnlyEnforceIf(is_high.Not())
            model.AddMaxEquality(extreme, [is_low, is_high])
            extreme_flags.append(extreme)
            objective.append(self.extreme_note_weight * extreme)

            if chord_context[index]:
                in_chord = model.NewBoolVar(f"chord_tone_{index}")
                rows = [
                    [pitch, int(pitch % 12 in chord_context[index])]
                    for pitch in domain
                ]
                model.AddAllowedAssignments([variable, in_chord], rows)
                weight = self.chord_tone_weight * (
                    2 if index in accents else 1
                )
                objective.append(-weight * in_chord)

        for index in range(1, len(variables)):
            target_interval = int(targets[index] - targets[index - 1])
            interval = model.NewIntVar(-127, 127, f"interval_{index}")
            model.Add(interval == variables[index] - variables[index - 1])

            interval_deviation = model.NewIntVar(
                0, 254, f"interval_deviation_{index}"
            )
            model.AddAbsEquality(
                interval_deviation, interval - target_interval
            )
            objective.append(
                self.interval_deviation_weight * interval_deviation
            )

            absolute_interval = model.NewIntVar(0, 127, f"absolute_interval_{index}")
            model.AddAbsEquality(absolute_interval, interval)
            leap_excess = model.NewIntVar(0, 127, f"leap_excess_{index}")
            model.AddMaxEquality(
                leap_excess,
                [absolute_interval - profile.preferred_leap, 0],
            )
            objective.append(self.leap_penalty_weight * leap_excess)

            repeated_extreme = model.NewBoolVar(f"repeated_extreme_{index}")
            model.AddBoolAnd(
                [extreme_flags[index - 1], extreme_flags[index]]
            ).OnlyEnforceIf(repeated_extreme)
            model.AddBoolOr(
                [
                    extreme_flags[index - 1].Not(),
                    extreme_flags[index].Not(),
                ]
            ).OnlyEnforceIf(repeated_extreme.Not())
            objective.append(2 * repeated_extreme)

        model.Minimize(sum(objective))
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = self.max_time_seconds
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = self.seed
        status = solver.Solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return None
        return (
            [int(solver.Value(variable)) for variable in variables],
            int(round(solver.ObjectiveValue())),
        )

    def _solve_dynamic_programming(
        self,
        targets: Sequence[int],
        domains: Sequence[Sequence[int]],
        profile,
        chord_context: Sequence[set[int]],
        accents: set[int],
        comfort_weight: int,
    ) -> list[int]:
        """Deterministic fallback with the same local cost structure."""
        costs: list[dict[int, tuple[int, int | None]]] = []
        first = {
            pitch: (
                self._note_cost(
                    pitch, targets[0], 0, profile,
                    chord_context, accents, comfort_weight,
                ),
                None,
            )
            for pitch in domains[0]
        }
        costs.append(first)

        for index in range(1, len(targets)):
            previous_costs = costs[-1]
            current_costs: dict[int, tuple[int, int | None]] = {}
            target_interval = int(targets[index] - targets[index - 1])
            for pitch in domains[index]:
                note_cost = self._note_cost(
                    pitch, targets[index], index, profile,
                    chord_context, accents, comfort_weight,
                )
                choices = [
                    (
                        previous_cost
                        + self._edge_cost(previous_pitch, pitch, target_interval, profile)
                        + note_cost,
                        previous_pitch,
                    )
                    for previous_pitch, (previous_cost, _) in previous_costs.items()
                ]
                current_costs[pitch] = min(choices)
            costs.append(current_costs)

        final_pitch = min(
            costs[-1], key=lambda pitch: costs[-1][pitch][0]
        )
        result = [final_pitch]
        for index in range(len(costs) - 1, 0, -1):
            previous = costs[index][result[-1]][1]
            if previous is None:
                raise RuntimeError("melody optimizer fallback lost its predecessor")
            result.append(previous)
        result.reverse()
        return result


__all__ = ["MelodyConstraintOptimizer", "MelodyOptimizationResult"]
