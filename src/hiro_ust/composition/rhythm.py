"""Meter-aware rhythmic allocation backed by OR-Tools CP-SAT.

The planner keeps a phrase's target duration while choosing quantized note
values. Word-boundary accents can be softly encouraged onto beat/eighth-note
pulses. The fallback is deterministic and preserves the same tick constraints.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from hiro_ust.score.models import TimeSignature


@dataclass(frozen=True)
class RhythmicNote:
    position: int
    duration: int
    accent: bool = False

    @property
    def end_tick(self) -> int:
        return self.position + self.duration


@dataclass(frozen=True)
class RhythmPlan:
    notes: tuple[RhythmicNote, ...]
    total_ticks: int
    target_ticks: int
    solver: str


class RhythmPlanner:
    """Fit desired note lengths to a shared rhythmic grid and meter."""

    DEFAULT_STEPS = tuple(range(1, 33))

    def __init__(
        self,
        *,
        resolution: int = 480,
        meter: TimeSignature | None = None,
        grid_ticks: int = 60,
        seed: int = 1234,
        max_time_seconds: float = 0.5,
    ) -> None:
        self.resolution = int(resolution)
        self.meter = meter or TimeSignature()
        self.grid_ticks = int(grid_ticks)
        self.seed = int(seed)
        self.max_time_seconds = float(max_time_seconds)
        if self.resolution < 1:
            raise ValueError("resolution must be positive")
        if self.grid_ticks < 1:
            raise ValueError("grid_ticks must be positive")
        if self.max_time_seconds <= 0:
            raise ValueError("max_time_seconds must be positive")
        self.beat_ticks = self.meter.ticks_per_beat(self.resolution)

    def plan(
        self,
        desired_durations: Sequence[int],
        *,
        start_tick: int = 0,
        accent_indices: Sequence[int] = (),
        pause_before: Mapping[int, int] | None = None,
        fixed_durations: Mapping[int, int] | None = None,
        target_ticks: int | None = None,
        min_duration: int = 60,
        max_duration: int = 1920,
    ) -> RhythmPlan:
        desired = tuple(int(value) for value in desired_durations)
        if not desired:
            return RhythmPlan((), 0, 0, "empty")
        if any(value <= 0 for value in desired):
            raise ValueError("desired note durations must be positive")
        if start_tick < 0:
            raise ValueError("start_tick cannot be negative")
        if min_duration < 1 or max_duration < min_duration:
            raise ValueError("invalid note-duration limits")

        fixed = {int(i): int(v) for i, v in (fixed_durations or {}).items()}
        for index, duration in fixed.items():
            if not 0 <= index < len(desired):
                raise ValueError(f"fixed-duration index {index} is out of range")
            if duration < 1:
                raise ValueError("fixed note durations must be positive")

        pauses = {int(i): int(v) for i, v in (pause_before or {}).items()}
        for index, pause in pauses.items():
            if not 0 <= index < len(desired) or pause < 0:
                raise ValueError("pause_before contains an invalid index or duration")

        accents = {int(i) for i in accent_indices}
        if any(i < 0 or i >= len(desired) for i in accents):
            raise ValueError("accent index is out of range")

        grid = self.grid_ticks
        rounded_target = (
            int(target_ticks)
            if target_ticks is not None
            else int(round(sum(desired) / grid) * grid)
        )
        minimum_total = sum(fixed.values()) + (
            len(desired) - len(fixed)
        ) * min_duration
        if rounded_target < minimum_total:
            rounded_target = int(
                ((minimum_total + grid - 1) // grid) * grid
            )
        if rounded_target <= 0:
            raise ValueError("target phrase duration must be positive")

        max_allowed = max(max_duration, max(desired), max(fixed.values(), default=0))
        candidates = sorted(
            {
                max(min_duration, grid * step)
                for step in self.DEFAULT_STEPS
                if grid * step <= max_allowed
            }
            | set(fixed.values())
        )
        if not candidates:
            raise ValueError("no valid rhythmic note values are available")
        if rounded_target > len(desired) * max(candidates):
            raise ValueError("target duration exceeds the available note-value range")

        durations = self._solve_cp_sat(
            desired,
            rounded_target,
            candidates,
            fixed,
            accents,
            pauses,
            start_tick,
        )
        solver_name = "ortools-cp-sat"
        if durations is None:
            durations = self._solve_fallback(
                desired, rounded_target, candidates, fixed
            )
            solver_name = "deterministic-fallback"

        events: list[RhythmicNote] = []
        cursor = int(start_tick)
        for index, duration in enumerate(durations):
            cursor += pauses.get(index, 0)
            events.append(
                RhythmicNote(
                    position=cursor,
                    duration=int(duration),
                    accent=index in accents,
                )
            )
            cursor += int(duration)

        if sum(durations) != rounded_target:
            raise RuntimeError("rhythm solver returned a phrase with the wrong duration")
        return RhythmPlan(
            notes=tuple(events),
            total_ticks=sum(durations),
            target_ticks=rounded_target,
            solver=solver_name,
        )

    def _solve_cp_sat(
        self,
        desired: tuple[int, ...],
        target: int,
        candidates: Sequence[int],
        fixed: Mapping[int, int],
        accents: set[int],
        pauses: Mapping[int, int],
        start_tick: int,
    ) -> list[int] | None:
        try:
            from ortools.sat.python import cp_model
        except ImportError:
            return None

        model = cp_model.CpModel()
        duration_vars = []
        objective = []
        max_deviation = max(target, max(desired)) + max(candidates)

        for index, wanted in enumerate(desired):
            if index in fixed:
                variable = model.NewIntVar(
                    fixed[index], fixed[index], f"duration_{index}"
                )
            else:
                variable = model.NewIntVarFromDomain(
                    cp_model.Domain.FromValues(list(candidates)),
                    f"duration_{index}",
                )
            duration_vars.append(variable)
            deviation = model.NewIntVar(
                0, max_deviation, f"duration_deviation_{index}"
            )
            model.AddAbsEquality(deviation, variable - wanted)
            objective.append(10 * deviation)

        model.Add(sum(duration_vars) == target)

        # Word accents are encouraged to begin on the beat or eighth-note
        # offbeat, but never made a hard requirement that breaks lyric timing.
        starts = []
        upper_start = start_tick + target + sum(pauses.values())
        for index in range(len(desired)):
            start = model.NewIntVar(start_tick, upper_start, f"start_{index}")
            starts.append(start)
        model.Add(starts[0] == start_tick + pauses.get(0, 0))
        for index in range(1, len(desired)):
            model.Add(
                starts[index]
                == starts[index - 1]
                + duration_vars[index - 1]
                + pauses.get(index, 0)
            )

        if self.beat_ticks > 1:
            preferred_phases = {0, self.beat_ticks // 2}
            for index in sorted(accents):
                phase = model.NewIntVar(0, self.beat_ticks - 1, f"phase_{index}")
                on_pulse = model.NewBoolVar(f"accent_pulse_{index}")
                model.AddModuloEquality(phase, starts[index], self.beat_ticks)
                allowed = [
                    (value, int(value in preferred_phases))
                    for value in range(self.beat_ticks)
                ]
                model.AddAllowedAssignments([phase, on_pulse], allowed)
                objective.append(120 * (1 - on_pulse))

        model.Minimize(sum(objective))
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = self.max_time_seconds
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = self.seed
        status = solver.Solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return None
        return [int(solver.Value(value)) for value in duration_vars]

    @staticmethod
    def _solve_fallback(
        desired: tuple[int, ...],
        target: int,
        candidates: Sequence[int],
        fixed: Mapping[int, int],
    ) -> list[int]:
        """Find the minimum-deviation exact sum using deterministic DP."""
        option_lists = [
            [int(fixed[index])] if index in fixed else list(candidates)
            for index in range(len(desired))
        ]
        minimum_remaining = [0] * (len(desired) + 1)
        maximum_remaining = [0] * (len(desired) + 1)
        for index in range(len(desired) - 1, -1, -1):
            minimum_remaining[index] = (
                minimum_remaining[index + 1] + min(option_lists[index])
            )
            maximum_remaining[index] = (
                maximum_remaining[index + 1] + max(option_lists[index])
            )

        # total -> (cost, chosen durations)
        states: dict[int, tuple[int, tuple[int, ...]]] = {0: (0, ())}
        for index, options in enumerate(option_lists):
            next_states: dict[int, tuple[int, tuple[int, ...]]] = {}
            for subtotal, (cost, path) in states.items():
                for duration in options:
                    next_total = subtotal + int(duration)
                    if next_total + minimum_remaining[index + 1] > target:
                        continue
                    if next_total + maximum_remaining[index + 1] < target:
                        continue
                    candidate_cost = cost + abs(int(duration) - desired[index])
                    current = next_states.get(next_total)
                    candidate_path = path + (int(duration),)
                    if (
                        current is None
                        or candidate_cost < current[0]
                        or (
                            candidate_cost == current[0]
                            and candidate_path < current[1]
                        )
                    ):
                        next_states[next_total] = (
                            candidate_cost,
                            candidate_path,
                        )
            states = next_states
            if not states:
                break

        solution = states.get(int(target))
        if solution is None:
            raise ValueError(
                "target duration cannot be represented by available note values"
            )
        return list(solution[1])



__all__ = ["RhythmicNote", "RhythmPlan", "RhythmPlanner"]
