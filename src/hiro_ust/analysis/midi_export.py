"""MIDI export for the canonical Hiro score model."""
from __future__ import annotations

from pathlib import Path

from hiro_ust.score.models import Score


def write_midi(score: Score, path: str | Path):
    """Write a monophonic reference MIDI file and return the Mido MidiFile.

    USTX remains the lossless vocal-project format. MIDI output rounds fractional
    MIDI pitches to the nearest semitone because note-specific cent tuning and
    overlapping pitch bends are not represented by this simple reference export.
    """
    try:
        import mido
    except ImportError as exc:
        raise RuntimeError("mido is required for MIDI export") from exc

    score.validate()
    midi = mido.MidiFile(ticks_per_beat=score.resolution)
    track = mido.MidiTrack()
    midi.tracks.append(track)
    absolute_events = [
        (
            0,
            0,
            mido.MetaMessage(
                "set_tempo", tempo=mido.bpm2tempo(float(score.tempo)), time=0
            ),
        ),
        (
            0,
            1,
            mido.MetaMessage(
                "time_signature",
                numerator=score.meter.numerator,
                denominator=score.meter.denominator,
                time=0,
            ),
        ),
    ]

    for note in score.notes:
        midi_pitch = max(0, min(127, int(round(note.pitch))))
        velocity = max(1, min(127, int(note.velocity)))
        absolute_events.append(
            (
                note.position,
                3,
                mido.Message(
                    "note_on", note=midi_pitch, velocity=velocity, channel=0
                ),
            )
        )
        absolute_events.append(
            (
                note.end_tick,
                2,
                mido.Message(
                    "note_off", note=midi_pitch, velocity=0, channel=0
                ),
            )
        )

    absolute_events.sort(key=lambda item: (item[0], item[1]))
    previous_tick = 0
    for tick, _, message in absolute_events:
        message.time = int(tick - previous_tick)
        track.append(message)
        previous_tick = tick

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    midi.save(str(destination))
    return midi


__all__ = ["write_midi"]
