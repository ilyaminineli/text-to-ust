"""Versioned interchange between Hiro's tick score and Reawarp's event score.

The adapter deliberately has no runtime dependency on Reawarp. It emits the
stable `eli_lab_musical_score` JSON contract that Reawarp can ingest through
its own score boundary. Beat positions are represented as exact rational
strings; Japanese lyric/phoneme data stays attached to each voice event.
"""
from __future__ import annotations

from fractions import Fraction
from typing import Any, Mapping

from .models import Score


FORMAT = "eli_lab_musical_score"
SCHEMA_VERSION = 1


def _fraction(value: int, divisor: int) -> str:
    return str(Fraction(value, divisor))


def score_to_interchange(score: Score, *, voice_id: str = "vocal") -> dict[str, Any]:
    """Serialize a validated Hiro score into a Reawarp-friendly event document."""
    score.validate()
    if not voice_id or not voice_id.strip():
        raise ValueError("voice_id cannot be empty")

    ticks_per_quarter = score.resolution
    ticks_per_beat_unit = score.meter.ticks_per_beat(score.resolution)
    events: list[dict[str, Any]] = []
    for index, note in enumerate(score.notes):
        events.append(
            {
                "event_id": f"hiro-{index:06d}",
                "voice_id": voice_id,
                "onset_beats": _fraction(note.position, ticks_per_quarter),
                "duration_beats": _fraction(note.duration, ticks_per_quarter),
                "kind": "note",
                "pitch": float(note.pitch),
                "velocity": note.velocity / 127.0,
                "articulation": "staccato" if note.phoneme == "っ" else "default",
                "parameters": {
                    "lyric": note.lyric,
                    "phoneme": note.phoneme,
                    "section_index": note.section_index,
                    "line_index": note.line_index,
                    "accent": note.accent,
                    "source_application": "hiro-ust",
                    "source_note_index": index,
                },
                "tags": ["vocal", "japanese-lyric"],
                "source_id": f"hiro-note-{index:06d}",
                "tuning_id": "12tet",
            }
        )

    sections = [
        {
            "name": section.name,
            "start_beats": _fraction(section.start_tick, ticks_per_quarter),
            "end_beats": _fraction(section.end_tick, ticks_per_quarter),
            "index": section.index,
            "family": section.family,
            "role": section.role,
        }
        for section in score.sections
    ]
    tempo_changes = [
        {
            "at_beats": _fraction(change.position, ticks_per_quarter),
            "bpm": float(change.bpm),
            "interpolation_to_next": "step",
        }
        for change in score.tempo_changes
    ]
    if not tempo_changes or Fraction(tempo_changes[0]["at_beats"]) != 0:
        tempo_changes.insert(
            0,
            {
                "at_beats": "0",
                "bpm": float(score.tempo),
                "interpolation_to_next": "step",
            },
        )

    return {
        "format": FORMAT,
        "schema_version": SCHEMA_VERSION,
        "title": score.name,
        "timebase": {
            "unit": "quarter_note_beats",
            "source_resolution": ticks_per_quarter,
            "meter": {
                "numerator": score.meter.numerator,
                "denominator": score.meter.denominator,
                "ticks_per_meter_beat": ticks_per_beat_unit,
            },
        },
        "tempo_map": tempo_changes,
        "key_signature": score.key_signature,
        "voices": [{"voice_id": voice_id, "role": "lead_vocal", "language": "ja"}],
        "events": events,
        "sections": sections,
        "metadata": {
            "source_application": "hiro-ust",
            "source_schema_version": 1,
            "pitch_unit": "midi_semitones",
            "duration_unit": "quarter_note_beats",
            "lyric_metadata_policy": "preserve_in_event_parameters",
        },
    }


def score_from_interchange(document: Mapping[str, Any]) -> Score:
    """Reconstruct a Hiro score from an unchanged interchange document.

    This is intentionally strict: unknown top-level formats and unrepresentable
    fractional tick values are rejected rather than silently rounded.
    """
    if document.get("format") != FORMAT:
        raise ValueError(f"unsupported score interchange format: {document.get('format')!r}")
    if document.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported score interchange schema version")

    timebase = document.get("timebase")
    if not isinstance(timebase, Mapping) or timebase.get("unit") != "quarter_note_beats":
        raise ValueError("timebase must use quarter_note_beats")
    resolution = int(timebase.get("source_resolution", 0))
    if resolution < 1:
        raise ValueError("source_resolution must be positive")
    meter_data = timebase.get("meter")
    if not isinstance(meter_data, Mapping):
        raise ValueError("timebase meter is required")

    from .models import ScoreNote, ScoreSection, TempoChange, TimeSignature

    meter = TimeSignature(
        int(meter_data.get("numerator", 4)),
        int(meter_data.get("denominator", 4)),
    )

    def to_tick(value: Any, label: str) -> int:
        try:
            beats = Fraction(str(value))
        except (ValueError, ZeroDivisionError) as exc:
            raise ValueError(f"{label} must be a rational beat value") from exc
        ticks = beats * resolution
        if ticks.denominator != 1:
            raise ValueError(f"{label} cannot be represented at source resolution")
        return int(ticks)

    tempo_data = document.get("tempo_map") or []
    tempo_changes = [
        TempoChange(
            to_tick(item.get("at_beats", 0), "tempo position"),
            float(item["bpm"]),
        )
        for item in tempo_data
    ]
    if tempo_changes:
        if tempo_changes[0].position != 0:
            raise ValueError("tempo map must begin at beat zero")
        if any(
            left.position >= right.position
            for left, right in zip(tempo_changes, tempo_changes[1:])
        ):
            raise ValueError("tempo changes must be strictly increasing")
    default_tempo = float(tempo_changes[0].bpm if tempo_changes else 120.0)

    notes: list[ScoreNote] = []
    for event in document.get("events", []):
        if event.get("kind") != "note":
            continue
        parameters = event.get("parameters") or {}
        notes.append(
            ScoreNote(
                position=to_tick(event.get("onset_beats", 0), "event onset"),
                duration=to_tick(event.get("duration_beats", 0), "event duration"),
                pitch=float(event["pitch"]),
                lyric=str(parameters.get("lyric", "")),
                phoneme=str(parameters.get("phoneme", "")),
                section_index=int(parameters.get("section_index", 0)),
                line_index=int(parameters.get("line_index", 0)),
                velocity=max(0, min(127, round(float(event.get("velocity", 80 / 127)) * 127))),
                accent=bool(parameters.get("accent", False)),
            )
        )
    notes.sort(key=lambda item: (item.position, item.end_tick))
    sections = [
        ScoreSection(
            name=str(item.get("name", "Section")),
            start_tick=to_tick(item.get("start_beats", 0), "section start"),
            end_tick=to_tick(item.get("end_beats", 0), "section end"),
            index=int(item.get("index", index)),
            family=str(item.get("family", "main")),
            role=str(item.get("role", "section")),
        )
        for index, item in enumerate(document.get("sections", []))
    ]
    score = Score(
        name=str(document.get("title", "Imported score")),
        tempo=default_tempo,
        resolution=resolution,
        meter=meter,
        key_signature=str(document.get("key_signature", "C")),
        notes=notes,
        sections=sections,
        tempo_changes=tempo_changes,
    )
    score.validate()
    return score
