"""Japanese mora-aware duration weighting and punctuation breathing."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MoraTiming:
    phoneme: str
    kind: str
    duration_factor: float


@dataclass(frozen=True)
class LineBreath:
    punctuation: str
    pause_ticks: int
    strength: float


class JapaneseProsodyPlanner:
    """Convert Japanese mora classes and punctuation into conservative timing."""

    DURATION_FACTORS = {
        "vowel": 1.08,
        "consonant_vowel": 1.0,
        "nasal": 0.82,
        "geminate": 0.25,
        "other": 0.9,
    }

    LINE_PAUSE_FACTORS = {
        "。": (2.0, 1.0),
        ".": (1.75, 0.9),
        "！": (2.0, 1.0),
        "!": (2.0, 1.0),
        "？": (1.8, 0.9),
        "?": (1.8, 0.9),
        "…": (1.5, 0.55),
        "、": (1.25, 0.45),
        "，": (1.25, 0.45),
        ",": (1.25, 0.45),
    }

    @classmethod
    def classify(cls, phoneme: str) -> MoraTiming:
        value = str(phoneme).strip().casefold()
        if value in {"っ", "xtsu", "ltsu"}:
            kind = "geminate"
        elif value in {"ん", "n", "m"}:
            kind = "nasal"
        elif value in {"a", "i", "u", "e", "o"}:
            kind = "vowel"
        elif value and value[-1] in "aeiou":
            kind = "consonant_vowel"
        else:
            kind = "other"
        return MoraTiming(
            phoneme=value,
            kind=kind,
            duration_factor=cls.DURATION_FACTORS[kind],
        )

    def adjust_duration(
        self,
        duration: int,
        phoneme: str,
        *,
        word_role: str = "neutral",
        grid_ticks: int = 60,
    ) -> int:
        """Weight a duration by mora class and lexical role."""
        base = max(1, int(duration))
        timing = self.classify(phoneme)
        if timing.kind == "geminate":
            return max(1, int(grid_ticks))
        role_factor = {
            "content": 1.03,
            "function": 0.94,
            "neutral": 1.0,
        }.get(str(word_role), 1.0)
        factor = timing.duration_factor * role_factor
        return max(1, int(round(base * factor)))

    @staticmethod
    def word_pause(base_length: int) -> int:
        return max(60, int(base_length) // 2)

    def line_breath(self, punctuation: str, base_length: int) -> LineBreath:
        mark = str(punctuation or "").strip()
        factor, strength = self.LINE_PAUSE_FACTORS.get(mark, (1.0, 0.25))
        pause = max(60, int(round(int(base_length) * factor / 60)) * 60)
        return LineBreath(mark, pause, strength)

    def section_breath(self, punctuation: str, base_length: int) -> LineBreath:
        breath = self.line_breath(punctuation, base_length)
        # A form transition still receives a clear pause, even after a comma.
        return LineBreath(
            breath.punctuation,
            max(int(base_length), breath.pause_ticks),
            max(0.5, breath.strength),
        )


__all__ = ["JapaneseProsodyPlanner", "MoraTiming", "LineBreath"]
