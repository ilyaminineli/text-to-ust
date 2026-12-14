from fractions import Fraction

import pytest

from hiro_ust.score import Score, ScoreNote, ScoreSection, TimeSignature
from hiro_ust.score.interchange import (
    FORMAT,
    SCHEMA_VERSION,
    score_from_interchange,
    score_to_interchange,
)


def _score():
    return Score(
        name="声の断片",
        tempo=137,
        resolution=480,
        meter=TimeSignature(7, 8),
        key_signature="D minor",
        notes=[
            ScoreNote(0, 240, 60.5, "あ", "a", 0, 0, 96, True),
            ScoreNote(360, 60, 60, "っ", "っ", 0, 0, 80, False),
            ScoreNote(600, 180, 63, "きゃ", "kya", 0, 1, 88, False),
        ],
        sections=[ScoreSection("Verse 1", 0, 780, 0, "verse", "verse")],
    )


def test_interchange_preserves_rational_beats_and_japanese_metadata():
    source = _score()
    payload = score_to_interchange(source)
    assert payload["format"] == FORMAT
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["events"][2]["onset_beats"] == "5/4"
    assert payload["events"][2]["duration_beats"] == "3/8"
    assert payload["events"][0]["pitch"] == 60.5
    assert payload["events"][0]["parameters"]["lyric"] == "あ"
    assert payload["events"][0]["parameters"]["phoneme"] == "a"
    assert payload["sections"][0]["role"] == "verse"


def test_interchange_round_trip_preserves_core_score_fields():
    source = _score()
    restored = score_from_interchange(score_to_interchange(source))
    assert restored.name == source.name
    assert restored.tempo == source.tempo
    assert restored.resolution == source.resolution
    assert restored.meter == source.meter
    assert restored.key_signature == source.key_signature
    assert restored.notes == source.notes
    assert restored.sections == source.sections


def test_interchange_rejects_unknown_schema_and_unrepresentable_ticks():
    payload = score_to_interchange(_score())
    payload["schema_version"] = 99
    with pytest.raises(ValueError, match="schema"):
        score_from_interchange(payload)
    payload = score_to_interchange(_score())
    payload["events"][0]["onset_beats"] = "1/7"
    with pytest.raises(ValueError, match="source resolution"):
        score_from_interchange(payload)


def test_interchange_adds_initial_tempo_point():
    payload = score_to_interchange(
        Score(name="no-tempo-change", tempo=120, notes=[ScoreNote(0, 480, 60, "あ")])
    )
    assert Fraction(payload["tempo_map"][0]["at_beats"]) == 0
    assert payload["tempo_map"][0]["bpm"] == 120
