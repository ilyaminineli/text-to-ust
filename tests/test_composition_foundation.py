from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

import mido
import pytest
import yaml

from hiro_ust.analysis.midi_export import write_midi
from hiro_ust.composition.harmony import HarmonyPlanner
from hiro_ust.composition.rhythm import RhythmPlanner
from hiro_ust.config import GeneratorConfig
from hiro_ust.core import HiroUSTProcessor
from hiro_ust.generator import USTWriter
from hiro_ust.generator.ustx_writer import USTXWriter
from hiro_ust.language.japanese import OpenJTalkAnalyzer
from hiro_ust.score import Score, ScoreNote, ScoreSection, TimeSignature, TickTimeline


def test_time_signature_calculates_compound_meter_bar_and_beat_lengths():
    meter = TimeSignature(6, 8)

    assert meter.ticks_per_beat(480) == 240
    assert meter.ticks_per_bar(480) == 1440


def test_time_signature_rejects_non_power_of_two_denominator():
    with pytest.raises(ValueError, match="power of two"):
        TimeSignature(4, 6)


def test_timeline_locates_tick_in_bar_and_quantizes():
    timeline = TickTimeline(480, TimeSignature(4, 4))

    position = timeline.locate(2400)

    assert (position.bar, position.beat, position.tick_in_beat) == (2, 2, 0)
    assert timeline.quantize(245, 60) == 240
    assert timeline.next_bar(1920, inclusive=True) == 1920
    assert timeline.next_bar(1920) == 3840


def test_rhythm_planner_preserves_phrase_total_and_word_pause():
    planner = RhythmPlanner(seed=17)
    plan = planner.plan(
        [240, 60, 240, 180],
        start_tick=420,
        accent_indices=[2],
        pause_before={2: 120},
        fixed_durations={1: 60},
    )

    assert plan.total_ticks == plan.target_ticks
    assert sum(note.duration for note in plan.notes) == plan.target_ticks
    assert plan.notes[0].position == 420
    assert plan.notes[1].duration == 60
    assert plan.notes[2].position == plan.notes[1].end_tick + 120
    assert plan.notes[2].accent is True
    assert all(note.duration > 0 for note in plan.notes)


def test_rhythm_planner_is_reproducible_for_a_fixed_seed():
    desired = [213, 248, 232, 267, 194, 301]
    first = RhythmPlanner(seed=991).plan(
        desired, accent_indices=[2, 4], pause_before={2: 120}
    )
    second = RhythmPlanner(seed=991).plan(
        desired, accent_indices=[2, 4], pause_before={2: 120}
    )

    assert first == second


def test_score_rejects_overlapping_monophonic_notes():
    score = Score(
        name="overlap",
        notes=[
            ScoreNote(0, 480, 60, "あ"),
            ScoreNote(400, 240, 62, "い"),
        ],
    )

    with pytest.raises(ValueError, match="overlap"):
        score.validate()


def test_score_accepts_section_and_note_timeline():
    score = Score(
        name="test",
        meter=TimeSignature(3, 4),
        notes=[
            ScoreNote(0, 240, 60, "あ"),
            ScoreNote(240, 240, 62, "い"),
        ],
        sections=[ScoreSection("Verse", 0, 480, 0, "verse")],
    )

    score.validate()
    assert score.ticks_per_bar == 1440
    assert score.duration_ticks == 480


def test_harmony_planner_builds_roman_numeral_chord_events():
    planner = HarmonyPlanner()
    plan = planner.plan_progression(
        "C",
        "major",
        ["I", "V", "vi", "IV"],
        ticks_per_bar=1920,
    )

    assert len(plan.events) == 4
    assert plan.events[0].pitch_classes == (0, 4, 7)
    assert plan.chord_at(0) == plan.events[0]
    assert plan.chord_at(1920) == plan.events[1]
    assert plan.pitch_class_role(64, 0) == "chord_tone"
    assert plan.pitch_class_role(61, 0) == "non_chord_tone"


def test_harmony_planner_derives_key_signature_accidentals():
    assert HarmonyPlanner.key_signature_sharps("G", "major") == 1
    assert HarmonyPlanner.key_signature_sharps("F", "major") == -1


def test_ustx_writer_serializes_key_signature_and_meter_with_ruamel():
    writer = USTXWriter(
        "metadata",
        120,
        key=1,
        beat_per_bar=3,
        beat_unit=4,
    )
    writer.add_note(
        length=480,
        lyric="あ",
        note_num=67,
        pre_utter=0,
        voice_overlap=0,
        intensity=80,
        envelope="",
    )

    project = yaml.safe_load(writer.finalize())

    assert project["key"] == 1
    assert project["beat_per_bar"] == 3
    assert project["beat_unit"] == 4
    assert project["voice_parts"][0]["duration"] == 480


def test_classic_ust_writer_exposes_the_same_tick_position():
    writer = USTWriter("timeline", 120)
    writer.add_note(
        length=240,
        lyric="あ",
        note_num=60,
        pre_utter=0,
        voice_overlap=0,
        intensity=80,
        envelope="",
    )
    writer.add_rest(120)
    writer.add_small_tsu(60, length=60)

    assert writer.position == 420


def test_midi_export_writes_tempo_meter_and_note_events(tmp_path):
    score = Score(
        name="midi",
        tempo=100,
        meter=TimeSignature(3, 4),
        notes=[
            ScoreNote(0, 480, 60, "あ"),
            ScoreNote(600, 240, 64, "い"),
        ],
    )
    path = tmp_path / "midi.mid"

    midi = write_midi(score, path)
    reopened = mido.MidiFile(path)

    assert path.exists()
    assert midi.ticks_per_beat == 480
    assert reopened.tracks[0][0].type == "set_tempo"
    assert any(
        message.type == "time_signature"
        and message.numerator == 3
        and message.denominator == 4
        for message in reopened.tracks[0]
    )
    assert len([m for m in reopened.tracks[0] if m.type == "note_on"]) == 2


def test_openjtalk_adapter_exposes_pronunciation_and_accent_features(monkeypatch):
    fake = ModuleType("pyopenjtalk")
    fake.g2p = lambda text, kana=False: "カナ" if kana else "k a n a"
    fake.run_frontend = lambda text: [
        {
            "string": text,
            "pron": "カナ",
            "acc": 1,
            "mora_size": 2,
        }
    ]
    monkeypatch.setitem(sys.modules, "pyopenjtalk", fake)

    reading = OpenJTalkAnalyzer().analyze("かな")

    assert reading.kana == "カナ"
    assert reading.phonemes == ("k", "a", "n", "a")
    assert reading.tokens[0].accent == 1
    assert reading.tokens[0].mora_count == 2


def test_processor_builds_canonical_score_and_meter_aware_ustx():
    class Word:
        phonemes = ["a", "ka", "i"]
        melodic_role = "content"

    class Line:
        words = [Word()]
        punctuation = "。"

    class Section:
        name = "Verse 1"
        lines = [Line()]

    class Document:
        sections = [Section()]

    class Parser:
        def parse(self, _lyrics, _phonemizer):
            return Document()

    processor = HiroUSTProcessor(
        GeneratorConfig(
            meter_numerator=3,
            meter_denominator=4,
            length_var=0,
            stretch_prob=0,
        )
    )
    processor.lyric_parser = Parser()
    output = processor.process_lyrics("fixture", output_format="ustx")
    project = yaml.safe_load(output)

    assert processor.last_score is not None
    assert processor.last_score.meter == TimeSignature(3, 4)
    assert processor.last_score.ticks_per_bar == 1440
    assert len(processor.last_score.notes) == 3
    assert processor.last_score.sections[0].family == "verse"
    assert project["beat_per_bar"] == 3
    assert project["beat_unit"] == 4
    assert project["key"] == 0
    assert project["voice_parts"][0]["curves"]
    assert project["voice_parts"][0]["curves"][0]["abbr"] == "dyn"


def test_processor_can_also_build_the_canonical_score_for_classic_ust():
    class Word:
        phonemes = ["a", "i"]
        melodic_role = "content"

    class Line:
        words = [Word()]
        punctuation = ""

    class Section:
        name = "Main"
        lines = [Line()]

    class Document:
        sections = [Section()]

    class Parser:
        def parse(self, _lyrics, _phonemizer):
            return Document()

    processor = HiroUSTProcessor(
        GeneratorConfig(length_var=0, stretch_prob=0)
    )
    processor.lyric_parser = Parser()
    output = processor.process_lyrics("fixture", output_format="ust")

    assert "[#TRACKEND]" in output
    assert processor.last_score is not None
    assert processor.last_score.duration_ticks == 480


def test_vocal_profile_derives_comfortable_tessitura_inside_absolute_range():
    from hiro_ust.voice.profile import VocalProfile

    profile = VocalProfile.from_range(48, 76, preferred_leap=8)

    assert (profile.absolute_low, profile.absolute_high) == (48, 76)
    assert (profile.comfortable_low, profile.comfortable_high) == (51, 73)
    assert profile.preferred_leap == 8


def test_melody_optimizer_keeps_notes_in_scale_and_enforces_cadence():
    from hiro_ust.composition import MelodyConstraintOptimizer
    from hiro_ust.voice.profile import VocalProfile

    optimizer = MelodyConstraintOptimizer(seed=21)
    profile = VocalProfile.from_range(48, 76)
    targets = [60, 67, 72, 71, 68]
    positions = [0, 240, 480, 720, 960]

    result = optimizer.optimize(
        targets,
        positions,
        root=60,
        scale=[0, 2, 4, 5, 7, 9, 11],
        profile=profile,
        cadence_pitch_class=0,
    )

    assert len(result.pitches) == len(targets)
    assert result.pitches[-1] % 12 == 0
    assert all(48 <= pitch <= 76 for pitch in result.pitches)
    assert all((pitch - 60) % 12 in {0, 2, 4, 5, 7, 9, 11} for pitch in result.pitches)


def test_melody_optimizer_prefers_chord_tone_on_accented_note():
    from hiro_ust.composition import HarmonyPlanner, MelodyConstraintOptimizer
    from hiro_ust.voice.profile import VocalProfile

    harmony = HarmonyPlanner().plan_progression(
        "C", "major", ["I"], ticks_per_bar=1920
    )
    result = MelodyConstraintOptimizer(seed=22).optimize(
        [61],
        [0],
        root=60,
        scale=list(range(12)),
        profile=VocalProfile.from_range(48, 76),
        harmony_plan=harmony,
        accent_indices=[0],
    )

    assert result.pitches[0] % 12 in {0, 4, 7}


def test_harmony_progression_loops_across_song_bars():
    harmony = HarmonyPlanner().plan_progression(
        "C", "major", ["I", "V", "vi", "IV"],
        ticks_per_bar=1920,
        loop=True,
    )

    assert harmony.chord_at(0) == harmony.chord_at(4 * 1920)
    assert harmony.chord_at(1920).roman_numeral == "V"


def test_processor_connects_optional_harmony_progression_to_pitch_optimization():
    class Word:
        phonemes = ["a", "ka", "i", "shi"]
        melodic_role = "content"

    class Line:
        words = [Word()]
        punctuation = "。"

    class Section:
        name = "Verse 1"
        lines = [Line()]

    class Document:
        sections = [Section()]

    class Parser:
        def parse(self, _lyrics, _phonemizer):
            return Document()

    processor = HiroUSTProcessor(
        GeneratorConfig(
            harmony_progression="I, V, vi, IV",
            harmony_mode="major",
            length_var=0,
            stretch_prob=0,
        )
    )
    processor.lyric_parser = Parser()
    output = processor.process_lyrics("fixture", output_format="ustx")
    project = yaml.safe_load(output)

    assert processor.harmony_plan is not None
    assert [event.roman_numeral for event in processor.harmony_plan.events] == [
        "I", "V", "vi", "IV"
    ]
    assert len(project["voice_parts"][0]["notes"]) == 4


def test_ustx_key_metadata_uses_the_actual_scale_tonic():
    class Word:
        phonemes = ["a", "i"]
        melodic_role = "content"

    class Line:
        words = [Word()]
        punctuation = ""

    class Section:
        name = "Main"
        lines = [Line()]

    class Document:
        sections = [Section()]

    class Parser:
        def parse(self, _lyrics, _phonemizer):
            return Document()

    processor = HiroUSTProcessor(
        GeneratorConfig(
            root_key=60,
            scale="G Major",
            length_var=0,
            stretch_prob=0,
        )
    )
    processor.lyric_parser = Parser()
    project = yaml.safe_load(processor.process_lyrics("fixture", output_format="ustx"))

    assert processor.last_score.key_signature == "G major"
    assert project["key"] == 1


def test_ustx_writer_validates_and_serializes_part_expression_curves():
    writer = USTXWriter("curves", 120)
    writer.add_note(
        length=480,
        lyric="あ",
        note_num=60,
        pre_utter=0,
        voice_overlap=0,
        intensity=80,
        envelope="",
    )
    writer.add_curve("dyn", [0, 240, 480], [-8, 2, -6])
    project = yaml.safe_load(writer.finalize())

    assert project["voice_parts"][0]["curves"] == [
        {"abbr": "dyn", "xs": [0, 240, 480], "ys": [-8, 2, -6]}
    ]


def test_ustx_writer_rejects_invalid_expression_curve_positions():
    writer = USTXWriter("invalid-curves", 120)

    with pytest.raises(ValueError, match="strictly increasing"):
        writer.add_curve("dyn", [0, 240, 240], [-8, 2, -6])

    with pytest.raises(ValueError, match="between"):
        writer.add_curve("dyn", [0, 240], [-241, 2])


def test_expression_planner_creates_a_bounded_section_dynamics_arc():
    from hiro_ust.vocal import VocalExpressionPlanner

    score = Score(
        name="expression",
        notes=[
            ScoreNote(0, 240, 60, "あ", section_index=0, line_index=0, accent=True),
            ScoreNote(240, 240, 62, "い", section_index=0, line_index=0),
            ScoreNote(480, 240, 64, "う", section_index=0, line_index=0),
            ScoreNote(720, 240, 67, "え", section_index=0, line_index=1, accent=True),
        ],
        sections=[
            ScoreSection(
                "Chorus", 0, 960, 0, family="chorus", role="final_chorus"
            )
        ],
    )

    plan = VocalExpressionPlanner().plan(score)
    curve = plan.curves[0]

    assert curve.abbr == "dyn"
    assert len(curve.xs) == len(curve.ys)
    assert curve.xs == tuple(sorted(set(curve.xs)))
    assert all(-24 <= value <= 12 for value in curve.ys)
    assert max(curve.ys) >= 6
    assert curve.ys[-1] == 3


def test_processor_can_disable_expression_curve_generation():
    class Word:
        phonemes = ["a", "i"]
        melodic_role = "content"

    class Line:
        words = [Word()]
        punctuation = ""

    class Section:
        name = "Main"
        lines = [Line()]

    class Document:
        sections = [Section()]

    class Parser:
        def parse(self, _lyrics, _phonemizer):
            return Document()

    processor = HiroUSTProcessor(
        GeneratorConfig(
            expression_planning_enabled=False,
            length_var=0,
            stretch_prob=0,
        )
    )
    processor.lyric_parser = Parser()
    project = yaml.safe_load(processor.process_lyrics("fixture", output_format="ustx"))

    assert processor.last_expression_plan is None
    assert project["voice_parts"][0]["curves"] == []


def test_song_optimizer_enforces_independent_section_cadences():
    from hiro_ust.composition import MelodyConstraintOptimizer
    from hiro_ust.voice.profile import VocalProfile

    score = Score(
        name="two-section-cadences",
        notes=[
            ScoreNote(0, 240, 60, "あ", section_index=0, line_index=0),
            ScoreNote(240, 240, 62, "い", section_index=0, line_index=0),
            ScoreNote(1920, 240, 64, "う", section_index=1, line_index=0),
            ScoreNote(2160, 240, 65, "え", section_index=1, line_index=0),
        ],
        sections=[
            ScoreSection("Verse", 0, 480, 0, "verse", "verse"),
            ScoreSection("Final", 1920, 2400, 1, "chorus", "final_chorus"),
        ],
    )

    result = MelodyConstraintOptimizer(seed=54).optimize_song(
        score,
        root=60,
        scale=[0, 2, 4, 5, 7, 9, 11],
        profile=VocalProfile.from_range(48, 76),
        section_cadences={0: 7, 1: 0},
    )

    assert result.solver in {"ortools-cp-sat", "dynamic-programming"}
    assert score.notes[1].pitch % 12 == 7
    assert score.notes[3].pitch % 12 == 0
    score.validate()


def test_song_optimizer_keeps_gemination_note_fixed():
    from hiro_ust.composition import MelodyConstraintOptimizer
    from hiro_ust.voice.profile import VocalProfile

    score = Score(
        name="small-tsu",
        notes=[
            ScoreNote(0, 60, 60, "っ", phoneme="っ", section_index=0),
            ScoreNote(60, 240, 62, "あ", phoneme="a", section_index=0),
        ],
    )
    original = score.notes[0].pitch

    MelodyConstraintOptimizer(seed=55).optimize_song(
        score,
        root=60,
        scale=[0, 2, 4, 5, 7, 9, 11],
        profile=VocalProfile.from_range(48, 76),
    )

    assert score.notes[0].pitch == original


def test_song_optimizer_relaxes_transition_cost_at_phrase_boundaries():
    from hiro_ust.composition import MelodyConstraintOptimizer
    from hiro_ust.voice.profile import VocalProfile

    optimizer = MelodyConstraintOptimizer(seed=56)
    result = optimizer.optimize(
        [51, 73],
        [0, 1920],
        root=60,
        scale=list(range(12)),
        profile=VocalProfile.from_range(48, 76, preferred_leap=2),
        phrase_boundary_indices=[1],
    )

    assert result.pitches[0] == 51
    assert result.pitches[1] == 73


def test_classic_writer_pitch_updates_include_small_tsu_and_quartertones():
    writer = USTWriter("pitch-update", 120)
    writer.add_small_tsu(60, length=60)
    writer.add_note(
        length=240,
        lyric="あ",
        note_num=62,
        pre_utter=0,
        voice_overlap=0,
        intensity=80,
        envelope="",
    )

    writer.set_note_pitch(0, 60)
    writer.set_note_pitch(1, 62.5)
    output = writer.finalize()

    assert "[#0000]\nLength=60\nLyric=っ\nNoteNum=60" in output
    assert "NoteNum=62\n" in output
    assert "PBS=0;0\nPBW=10\nPBY=25" in output


def test_processor_serializes_the_final_whole_song_score_pitches():
    class Word:
        phonemes = ["a", "ka", "i", "shi"]
        melodic_role = "content"

    class Line:
        words = [Word()]
        punctuation = "。"

    class Section:
        name = "Verse 1"
        lines = [Line()]

    class Document:
        sections = [Section()]

    class Parser:
        def parse(self, _lyrics, _phonemizer):
            return Document()

    processor = HiroUSTProcessor(
        GeneratorConfig(
            melody_optimization_enabled=True,
            song_optimization_enabled=True,
            length_var=0,
            stretch_prob=0,
            quartertone_mode=True,
        )
    )
    processor.lyric_parser = Parser()
    project = yaml.safe_load(
        processor.process_lyrics("fixture", output_format="ustx")
    )
    notes = project["voice_parts"][0]["notes"]

    assert processor.last_score is not None
    assert len(notes) == len(processor.last_score.notes)
    for serialized, score_note in zip(notes, processor.last_score.notes):
        assert serialized["tone"] + serialized.get("tuning", 0) / 100 == pytest.approx(
            score_note.pitch
        )


def test_generator_config_can_disable_song_level_optimization():
    config = GeneratorConfig(song_optimization_enabled=False)

    assert config.song_optimization_enabled is False


def test_phrase_motif_memory_reuses_pitch_intervals_and_rhythm_ratios():
    from hiro_ust.composition import PhraseMotifMemory

    memory = PhraseMotifMemory()
    first = memory.apply(
        ["ka", "na", "ta"],
        [60, 62, 64],
        [60, 240, 120],
        role="chorus",
        root=60,
        scale=[0, 2, 4, 5, 7, 9, 11],
        low=48,
        high=84,
        grid_ticks=60,
    )
    second = memory.apply(
        ["ka", "na", "ta"],
        [65, 66, 67],
        [180, 120, 120],
        role="chorus",
        root=60,
        scale=[0, 2, 4, 5, 7, 9, 11],
        low=48,
        high=84,
        grid_ticks=60,
    )

    assert first.reused is False
    assert first.transform == "recorded"
    assert second.reused is True
    assert second.durations == (60, 240, 120)
    assert tuple(
        pitch - second.pitches[0] for pitch in second.pitches
    ) == (0, 2, 4)


def test_final_chorus_motif_return_transposes_and_augments_rhythm():
    from hiro_ust.composition import PhraseMotifMemory

    memory = PhraseMotifMemory(final_chorus_shift=3, final_augmentation=1.08)
    memory.apply(
        ["o", "chi", "ru"],
        [60, 62, 64],
        [120, 240, 120],
        role="chorus",
        root=60,
        scale=[0, 2, 4, 5, 7, 9, 11],
        low=48,
        high=84,
    )
    final = memory.apply(
        ["o", "chi", "ru"],
        [67, 69, 71],
        [120, 240, 120],
        role="final_chorus",
        root=60,
        scale=[0, 2, 4, 5, 7, 9, 11],
        low=48,
        high=84,
    )

    assert final.reused is True
    assert final.transform == "transposed_augmented"
    assert sum(final.durations) == 540
    assert all(48 <= pitch <= 84 for pitch in final.pitches)


def test_phrase_motif_memory_preserves_small_tsu_as_a_short_note():
    from hiro_ust.composition import PhraseMotifMemory

    memory = PhraseMotifMemory()
    memory.apply(
        ["a", "っ", "ta"],
        [60, 60, 62],
        [120, 60, 240],
        role="verse",
        root=60,
        scale=[0, 2, 4, 5, 7, 9, 11],
        low=48,
        high=84,
    )
    returned = memory.apply(
        ["a", "っ", "ta"],
        [62, 60, 64],
        [240, 60, 120],
        role="verse",
        root=60,
        scale=[0, 2, 4, 5, 7, 9, 11],
        low=48,
        high=84,
    )

    assert returned.durations[1] == 60
    assert sum(returned.durations) == 420


def test_processor_records_and_reuses_a_repeated_final_chorus_lyric():
    class Word:
        phonemes = ["o", "chi", "ru"]
        melodic_role = "content"

    class Line:
        words = [Word()]
        punctuation = ""

    class Section:
        def __init__(self, name):
            self.name = name
            self.lines = [Line()]

    class Document:
        sections = [Section("Chorus"), Section("Final Chorus")]

    class Parser:
        def parse(self, _lyrics, _phonemizer):
            return Document()

    processor = HiroUSTProcessor(
        GeneratorConfig(
            use_motifs=True,
            melody_optimization_enabled=False,
            song_optimization_enabled=False,
            length_var=0,
            stretch_prob=0,
        )
    )
    processor.lyric_parser = Parser()
    processor.process_lyrics("fixture", output_format="ustx")

    assert len(processor.last_motif_events) == 2
    assert processor.last_motif_events[0].transform == "recorded"
    assert processor.last_motif_events[1].reused is True
    assert processor.last_motif_events[1].transform == "transposed_augmented"
    assert sum(processor.last_motif_events[1].durations) > sum(
        processor.last_motif_events[0].durations
    )


def test_japanese_prosody_classifies_vowels_nasals_and_gemination():
    from hiro_ust.language.prosody import JapaneseProsodyPlanner

    planner = JapaneseProsodyPlanner()

    assert planner.classify("a").kind == "vowel"
    assert planner.classify("ka").kind == "consonant_vowel"
    assert planner.classify("n").kind == "nasal"
    assert planner.classify("っ").kind == "geminate"


def test_japanese_prosody_weights_nasal_and_geminate_note_durations():
    from hiro_ust.language.prosody import JapaneseProsodyPlanner

    planner = JapaneseProsodyPlanner()

    vowel = planner.adjust_duration(240, "a", word_role="content")
    nasal = planner.adjust_duration(240, "n", word_role="content")
    geminate = planner.adjust_duration(240, "っ", word_role="content")

    assert vowel > nasal
    assert geminate == 60


def test_japanese_prosody_expands_line_breath_for_sentence_punctuation():
    from hiro_ust.language.prosody import JapaneseProsodyPlanner

    planner = JapaneseProsodyPlanner()
    comma = planner.line_breath("、", 240)
    period = planner.line_breath("。", 240)
    question = planner.line_breath("？", 240)

    assert comma.pause_ticks == 300
    assert period.pause_ticks == 480
    assert question.pause_ticks == 420
    assert period.strength > comma.strength


def test_processor_uses_punctuation_aware_line_breaths():
    class WordA:
        phonemes = ["a"]
        melodic_role = "content"

    class WordB:
        phonemes = ["ka"]
        melodic_role = "content"

    class FirstLine:
        words = [WordA()]
        punctuation = "。"

    class SecondLine:
        words = [WordB()]
        punctuation = ""

    class Section:
        name = "Verse 1"
        lines = [FirstLine(), SecondLine()]

    class Document:
        sections = [Section()]

    class Parser:
        def parse(self, _lyrics, _phonemizer):
            return Document()

    processor = HiroUSTProcessor(
        GeneratorConfig(
            melody_optimization_enabled=False,
            song_optimization_enabled=False,
            use_motifs=False,
            length_var=0,
            stretch_prob=0,
        )
    )
    processor.lyric_parser = Parser()
    project = yaml.safe_load(processor.process_lyrics("fixture", output_format="ustx"))
    notes = project["voice_parts"][0]["notes"]

    assert len(notes) == 2
    assert notes[1]["position"] >= notes[0]["position"] + notes[0]["duration"] + 480


def test_core_mora_duration_model_keeps_gemination_short_and_nasal_weighted():
    class Word:
        phonemes = ["a", "n", "っ"]
        melodic_role = "content"

    class Line:
        words = [Word()]
        punctuation = ""

    class Section:
        name = "Verse 1"
        lines = [Line()]

    class Document:
        sections = [Section()]

    class Parser:
        def parse(self, _lyrics, _phonemizer):
            return Document()

    processor = HiroUSTProcessor(
        GeneratorConfig(
            melody_optimization_enabled=False,
            song_optimization_enabled=False,
            use_motifs=False,
            length_var=0,
            stretch_prob=0,
        )
    )
    processor.lyric_parser = Parser()
    project = yaml.safe_load(processor.process_lyrics("fixture", output_format="ustx"))
    durations = [note["duration"] for note in project["voice_parts"][0]["notes"]]

    assert durations[2] == 60
    assert durations[1] < durations[0]


def test_expression_planner_assigns_vibrato_to_phrase_endings_by_section_role():
    from hiro_ust.vocal import VocalExpressionPlanner

    score = Score(
        name="vibrato",
        notes=[
            ScoreNote(0, 240, 60, "あ", phoneme="a", section_index=0, line_index=0),
            ScoreNote(480, 360, 67, "い", phoneme="i", section_index=1, line_index=0),
            ScoreNote(960, 360, 62, "ん", phoneme="n", section_index=2, line_index=0),
            ScoreNote(1320, 360, 60, "っ", phoneme="っ", section_index=2, line_index=1),
        ],
        sections=[
            ScoreSection("Chorus", 0, 240, 0, "chorus", "chorus"),
            ScoreSection("Final Chorus", 480, 840, 1, "chorus", "final_chorus"),
            ScoreSection("Bridge", 960, 1680, 2, "bridge", "bridge"),
        ],
    )

    plan = VocalExpressionPlanner().plan(score)
    directives = {item.note_index: item for item in plan.vibrato}

    assert set(directives) == {0, 1}
    assert directives[1].depth > directives[0].depth
    assert directives[0].length <= 240
    assert directives[1].length <= 360


def test_ustx_writer_applies_validated_vibrato_directive():
    writer = USTXWriter("vibrato", 120)
    writer.add_note(
        length=240,
        lyric="あ",
        note_num=60,
        pre_utter=0,
        voice_overlap=0,
        intensity=80,
        envelope="",
    )
    writer.set_note_vibrato(
        0,
        {
            "length": 150,
            "period": 160,
            "depth": 38,
            "in": 20,
            "out": 24,
            "shift": 0,
            "drift": 8,
        },
    )
    note = yaml.safe_load(writer.finalize())["voice_parts"][0]["notes"][0]

    assert note["vibrato"]["length"] == 150
    assert note["vibrato"]["depth"] == 38


def test_ustx_writer_clamps_vibrato_length_to_note_duration():
    writer = USTXWriter("vibrato-clamp", 120)
    writer.add_note(
        length=120,
        lyric="あ",
        note_num=60,
        pre_utter=0,
        voice_overlap=0,
        intensity=80,
        envelope="",
    )
    writer.set_note_vibrato(0, {"length": 900, "depth": 140})
    note = yaml.safe_load(writer.finalize())["voice_parts"][0]["notes"][0]

    assert note["vibrato"]["length"] == 120
    assert note["vibrato"]["depth"] == 100


def test_processor_serializes_expression_planner_vibrato_to_ustx():
    class Word:
        phonemes = ["a", "ka", "i", "shi"]
        melodic_role = "content"

    class Line:
        words = [Word()]
        punctuation = "。"

    class Section:
        name = "Final Chorus"
        lines = [Line()]

    class Document:
        sections = [Section()]

    class Parser:
        def parse(self, _lyrics, _phonemizer):
            return Document()

    processor = HiroUSTProcessor(
        GeneratorConfig(
            use_motifs=False,
            length_var=0,
            stretch_prob=0,
        )
    )
    processor.lyric_parser = Parser()
    project = yaml.safe_load(processor.process_lyrics("fixture", output_format="ustx"))
    notes = project["voice_parts"][0]["notes"]

    assert processor.last_expression_plan is not None
    assert processor.last_expression_plan.vibrato
    planned = {
        item.note_index for item in processor.last_expression_plan.vibrato
    }
    serialized = {
        index for index, note in enumerate(notes)
        if note["vibrato"]["length"] > 0
    }
    assert serialized == planned
