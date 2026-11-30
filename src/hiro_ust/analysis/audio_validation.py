"""Rendered-vocal audio measurements powered by librosa.

This module is intentionally downstream of composition and USTX export. It
measures a rendered file; it does not attempt to synthesize a voicebank.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AudioAnalysis:
    path: str
    sample_rate: int
    duration_seconds: float
    rms: float
    zero_crossing_rate: float
    median_f0_hz: float | None
    voiced_frame_ratio: float


def analyze_rendered_audio(
    path: str | Path,
    *,
    fmin: float = 65.0,
    fmax: float = 1100.0,
) -> AudioAnalysis:
    """Measure loudness, duration, zero crossings and median voiced F0."""
    try:
        import librosa
        import numpy as np
    except ImportError as exc:
        raise RuntimeError(
            "librosa and numpy are required for rendered-audio analysis"
        ) from exc

    audio_path = Path(path)
    if not audio_path.is_file():
        raise FileNotFoundError(audio_path)
    if fmin <= 0 or fmax <= fmin:
        raise ValueError("F0 limits must satisfy 0 < fmin < fmax")

    signal, sample_rate = librosa.load(
        str(audio_path), sr=None, mono=True
    )
    if signal.size == 0:
        raise ValueError("audio file contains no samples")

    rms = float(np.mean(librosa.feature.rms(y=signal)))
    zcr = float(np.mean(librosa.feature.zero_crossing_rate(y=signal)))
    f0, voiced, _ = librosa.pyin(
        signal,
        fmin=float(fmin),
        fmax=float(fmax),
        sr=int(sample_rate),
    )
    voiced_values = f0[np.isfinite(f0)]
    median_f0 = (
        float(np.median(voiced_values))
        if voiced_values.size
        else None
    )
    voiced_ratio = float(np.mean(voiced)) if voiced.size else 0.0

    return AudioAnalysis(
        path=str(audio_path),
        sample_rate=int(sample_rate),
        duration_seconds=float(signal.size / sample_rate),
        rms=rms,
        zero_crossing_rate=zcr,
        median_f0_hz=median_f0,
        voiced_frame_ratio=voiced_ratio,
    )


__all__ = ["AudioAnalysis", "analyze_rendered_audio"]
