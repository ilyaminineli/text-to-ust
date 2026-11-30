"""Singer-specific pitch-range and tessitura constraints."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VocalProfile:
    """Absolute range, comfortable tessitura and preferred melodic leap."""

    name: str
    absolute_low: int
    absolute_high: int
    comfortable_low: int
    comfortable_high: int
    preferred_leap: int = 7

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("vocal profile name cannot be empty")
        if not 0 <= self.absolute_low < self.absolute_high <= 127:
            raise ValueError("absolute vocal range must be valid MIDI bounds")
        if not (
            self.absolute_low
            <= self.comfortable_low
            <= self.comfortable_high
            <= self.absolute_high
        ):
            raise ValueError("comfortable range must be inside the absolute range")
        if not 1 <= self.preferred_leap <= 24:
            raise ValueError("preferred_leap must be between 1 and 24 semitones")

    @classmethod
    def from_range(
        cls,
        low: int,
        high: int,
        *,
        name: str = "Configured voice",
        comfortable_low: int | None = None,
        comfortable_high: int | None = None,
        preferred_leap: int = 7,
        default_margin: int = 3,
    ) -> "VocalProfile":
        low = int(low)
        high = int(high)
        margin = max(0, int(default_margin))
        comfort_low = (
            low + margin if comfortable_low is None else int(comfortable_low)
        )
        comfort_high = (
            high - margin if comfortable_high is None else int(comfortable_high)
        )
        if comfort_low > comfort_high:
            comfort_low, comfort_high = low, high
        return cls(
            name=name,
            absolute_low=low,
            absolute_high=high,
            comfortable_low=comfort_low,
            comfortable_high=comfort_high,
            preferred_leap=int(preferred_leap),
        )


__all__ = ["VocalProfile"]
