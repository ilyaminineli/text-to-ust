import random
from dataclasses import dataclass

import yaml

from hiro_ust.config import GeneratorConfig
from hiro_ust.core import HiroUSTProcessor
from hiro_ust.analyzer.japanese import AnalyzerToken, JapaneseAnalysis
from hiro_ust.converter import HiroUSTGenerator, Phonemizer
from hiro_ust.converter.kana_to_hiragana import convert_lyrics
from hiro_ust.lyrics import LyricParser
from hiro_ust.generator import USTWriter
from hiro_ust.generator.ustx_writer import USTXWriter, _is_vowel
from hiro_ust.melody import SCALES
from hiro_ust.melody.phrase_engine import PhraseMelodyEngine
from hiro_ust.ui.melody_preview import notes_from_output


@dataclass
class FakeWord:
    phonemes: list[str]
    melodic_role: str = "neutral"


@dataclass
class FakeLine:
    words: list[FakeWord]
    punctuation: str = ""


@dataclass
class FakeSection:
    lines: list[FakeLine]
    name: str = "Main"


@dataclass
class FakeDocument:
    sections: list[FakeSection]


class FakeLyricParser:
    def __init__(self, phonemes: list[str]):
        self.document = FakeDocument(
            sections=[FakeSection(lines=[FakeLine(words=[FakeWord(phonemes)])])]
        )

    def parse(self, _lyrics, _phonemizer):
        return self.document


def make_processor(**config_values):
    processor = HiroUSTProcessor(GeneratorConfig(**config_values))
    processor.lyric_parser = FakeLyricParser(["a", "ka", "i", "shi"] * 8)
    return processor


def get_ustx_notes(text: str):
    project = yaml.safe_load(text)
    return project["voice_parts"][0]["notes"]


def test_root_note_transposes_scale_within_voice_range():
    c_major = PhraseMelodyEngine._scale_notes(60, SCALES["C Major"], 48, 76)
    d_major = PhraseMelodyEngine._scale_notes(62, SCALES["C Major"], 48, 76)

    assert 60 in c_major
    assert 60 not in d_major
    assert 62 in d_major
    assert all(48 <= note <= 76 for note in d_major)


def test_motif_setting_disables_motif_storage_and_reuse():
    engine = PhraseMelodyEngine(seed=12, use_motifs=False)

    for _ in range(5):
        engine.plan_phrase(5, 60)

    assert engine.motifs == []


def test_stepwise_mode_returns_bounded_note_sequence():
    engine = PhraseMelodyEngine(seed=24)
    notes = engine.render_stepwise(
        16,
        root=60,
        scale=SCALES["Major Pentatonic"],
        low=48,
        high=76,
        register=60,
    )

    assert len(notes) == 16
    assert all(
        note in PhraseMelodyEngine._scale_notes(
            60, SCALES["Major Pentatonic"], 48, 76
        )
        for note in notes
    )


def test_melodic_movement_preset_changes_leap_probability_and_limits():
    tight = HiroUSTProcessor(GeneratorConfig(intone_level="Tight (1)"))
    wild = HiroUSTProcessor(GeneratorConfig(intone_level="Wild (5)"))

    assert tight.melody.policy.leap_probability < wild.melody.policy.leap_probability
    assert tight.melody.policy.max_step_interval == 2
    assert tight.melody.policy.max_large_interval == 0
    assert tight.melody.policy.temperature == 0.32
    assert wild.melody.policy.max_step_interval == 8
    assert wild.melody.policy.max_large_interval == 12
    assert wild.melody.policy.temperature == 0.90


def test_lyric_parser_preserves_original_line_and_word_grouping():
    class FixtureAnalyzer:
        backend = "fixture"

        def analyze_detailed_many(self, texts):
            return [
                JapaneseAnalysis(
                    text=text,
                    reading=text,
                    spaced=text,
                    furigana=text,
                    tokens=(
                        AnalyzerToken(
                            surface=text,
                            reading=text,
                            lemma=text,
                            normalized=text,
                            pos="名詞",
                            pos_detail="一般",
                            start=0,
                            end=len(text),
                            kanji=False,
                            kana=True,
                            punctuation=False,
                        ),
                    ),
                )
                for text in texts
            ]

    document = LyricParser(analyzer=FixtureAnalyzer()).parse(
        "[Verse 1]\nあ い\nう", Phonemizer()
    )

    assert [section.name for section in document.sections] == ["Verse 1"]
    assert len(document.sections[0].lines) == 2
    assert [len(line.words) for line in document.sections[0].lines] == [2, 1]
    assert [line.text for line in document.sections[0].lines] == ["あ い", "う"]


def test_lyric_parser_preserves_analyzer_morphemes_and_pos():
    class FixtureAnalyzer:
        backend = "fixture"

        def analyze_detailed_many(self, texts):
            assert texts == ["心の端"]
            tokens = (
                AnalyzerToken(
                    surface="心",
                    reading="ココロ",
                    lemma="心",
                    normalized="心",
                    pos="名詞",
                    pos_detail="一般",
                    start=0,
                    end=1,
                    kanji=True,
                    kana=False,
                    punctuation=False,
                ),
                AnalyzerToken(
                    surface="の",
                    reading="ノ",
                    lemma="の",
                    normalized="の",
                    pos="助詞",
                    pos_detail="格助詞",
                    start=1,
                    end=2,
                    kanji=False,
                    kana=True,
                    punctuation=False,
                ),
                AnalyzerToken(
                    surface="端",
                    reading="ハシ",
                    lemma="端",
                    normalized="端",
                    pos="名詞",
                    pos_detail="一般",
                    start=2,
                    end=3,
                    kanji=True,
                    kana=False,
                    punctuation=False,
                ),
            )
            return [
                JapaneseAnalysis(
                    text="心の端",
                    reading="こころのはし",
                    spaced="心 の 端",
                    furigana="心(こころ)の端(はし)",
                    tokens=tokens,
                )
            ]

    document = LyricParser(analyzer=FixtureAnalyzer()).parse("心の端", Phonemizer())
    word = document.sections[0].lines[0].words[0]

    assert document.morpheme_count == 3
    assert document.kanji_word_count == 1
    assert word.kanji_count == 2
    assert [m.pos for m in word.morphemes] == ["名詞", "助詞", "名詞"]
    assert word.melodic_role == "content"
    assert word.phonemes == ["ko", "ko", "ro", "no", "ha", "shi"]


def test_tight_phrase_intervals_stay_within_the_configured_limit():
    tight = HiroUSTProcessor(GeneratorConfig(intone_level="Tight (1)"))
    plan = tight.melody.plan_phrase(32, 60)

    assert all(abs(interval) <= 2 for interval in plan.intervals)


def test_tight_rendered_phrase_respects_the_semitone_limit():
    tight = HiroUSTProcessor(GeneratorConfig(intone_level="Tight (1)"))
    plan = tight.melody.plan_phrase(32, 60)
    notes = tight.melody.render_phrase(
        plan,
        root=60,
        scale=SCALES["Major Pentatonic"],
        low=48,
        high=76,
    )

    assert all(abs(right - left) <= 2 for left, right in zip(notes, notes[1:]))


def test_melodic_movement_preset_changes_stepwise_output():
    tight = HiroUSTProcessor(GeneratorConfig(intone_level="Tight (1)"))
    wild = HiroUSTProcessor(GeneratorConfig(intone_level="Wild (5)"))

    def render(processor):
        return processor.melody.render_stepwise(
            24,
            root=60,
            scale=SCALES["Major Pentatonic"],
            low=48,
            high=76,
            register=60,
        )

    assert render(tight) != render(wild)


def test_phrase_planner_runs_once_per_line_and_keeps_word_boundaries():
    class SpyEngine(PhraseMelodyEngine):
        def __init__(self):
            super().__init__(seed=31)
            self.planned = []

        def plan_phrase(self, length, register, contour_bias=0.0, **kwargs):
            self.planned.append(
                {
                    "length": length,
                    "word_boundaries": tuple(kwargs.get("word_boundaries", ())),
                    "word_roles": tuple(kwargs.get("word_roles", ())),
                    "cadence_strength": kwargs.get("cadence_strength"),
                }
            )
            return super().plan_phrase(length, register, contour_bias, **kwargs)

    processor = HiroUSTProcessor(GeneratorConfig())
    processor.lyric_parser = type(
        "LineParser",
        (),
        {
            "parse": lambda self, lyrics, phonemizer: FakeDocument(
                sections=[
                    FakeSection(
                        lines=[
                            FakeLine(
                                words=[
                                    FakeWord(["a", "ka"], "content"),
                                    FakeWord(["i"], "function"),
                                ],
                                punctuation="。",
                            ),
                            FakeLine(words=[FakeWord(["shi"], "content")]),
                        ]
                    )
                ]
            ),
        },
    )()
    engine = SpyEngine()
    processor._create_melody_engine = lambda: engine

    processor.process_lyrics("fixture")

    assert len(engine.planned) == 2
    assert engine.planned[0]["length"] == 3
    assert engine.planned[0]["word_boundaries"] == (2,)
    assert engine.planned[0]["word_roles"] == ("function",)
    assert engine.planned[0]["cadence_strength"] == 1.0
    assert engine.planned[1]["length"] == 1
    assert engine.planned[1]["word_boundaries"] == ()


def test_particle_only_word_is_classified_as_a_function_word():
    from hiro_ust.lyrics import LyricMorpheme, LyricWord

    particle = AnalyzerToken(
        surface="の",
        reading="の",
        lemma="の",
        normalized="の",
        pos="助詞",
        pos_detail="格助詞",
        start=0,
        end=1,
        kanji=False,
        kana=True,
        punctuation=False,
    )
    word = LyricWord(
        text="の",
        morphemes=[LyricMorpheme(token=particle, phonemes=["no"])],
    )

    assert word.melodic_role == "function"


def test_phrase_plan_retains_internal_word_articulation_metadata():
    engine = PhraseMelodyEngine(seed=17)
    plan = engine.plan_phrase(
        9,
        60,
        word_boundaries=(3, 6),
        word_roles=("content", "function"),
        cadence_strength=0.88,
    )

    assert plan.length == 9
    assert plan.word_boundaries == (3, 6)
    assert plan.word_roles == ("content", "function")
    assert plan.cadence_strength == 0.88
    assert len(plan.intervals) == 8


def test_phrase_motifs_recur_between_complete_lines():
    from hiro_ust.melody.phrase_engine import MelodyPolicy

    engine = PhraseMelodyEngine(
        seed=92,
        policy=MelodyPolicy(motif_probability=1.0),
        use_motifs=True,
    )
    first = engine.plan_phrase(12, 60, word_boundaries=(4, 8))
    second = engine.plan_phrase(12, 62, word_boundaries=(3, 9))

    assert first.intervals == second.intervals
    assert len(engine.motifs) == 1


def test_one_note_line_can_be_planned_without_fake_extra_notes():
    engine = PhraseMelodyEngine(seed=8)
    plan = engine.plan_phrase(1, 60, cadence_strength=1.0)
    notes = engine.render_phrase(
        plan,
        root=60,
        scale=SCALES["Major Pentatonic"],
        low=48,
        high=76,
    )

    assert plan.length == 1
    assert plan.intervals == ()
    assert len(notes) == 1



def test_section_plans_give_verses_and_choruses_distinct_register_arcs():
    engine = PhraseMelodyEngine(seed=31)
    verse = engine.plan_section("Verse 1", [8, 8, 8], 60, 48, 76)
    chorus = engine.plan_section("Chorus", [8, 8, 8], 60, 48, 76)

    assert verse.family == "verse"
    assert chorus.family == "chorus"
    assert verse.line_registers[0] < verse.line_registers[-1]
    assert max(chorus.line_registers) >= max(verse.line_registers) + 4
    assert len(verse.line_contours) == 3
    assert len(chorus.line_contours) == 3


def test_repeated_chorus_sections_reuse_the_same_theme_and_register_identity():
    engine = PhraseMelodyEngine(seed=32)
    first = engine.plan_section("Chorus", [12, 12, 12], 60, 48, 76)
    verse = engine.plan_section("Verse 2", [12, 12, 12], 60, 48, 76)
    repeated = engine.plan_section("Chorus 2", [12, 12, 12], 60, 48, 76)
    first_line = engine.plan_phrase(12, 60, section_plan=first, section_line_index=0)
    repeated_line = engine.plan_phrase(12, 60, section_plan=repeated, section_line_index=0)

    assert first.family == repeated.family == "chorus"
    assert first.theme_intervals
    assert first.theme_intervals == repeated.theme_intervals
    assert first.line_registers == repeated.line_registers
    assert first.line_contours == repeated.line_contours
    assert first_line.intervals == repeated_line.intervals
    assert first_line.contour == repeated_line.contour
    assert verse.family == "verse"


def test_section_final_phrase_resolves_to_the_tonic():
    engine = PhraseMelodyEngine(seed=33)
    plan = engine.plan_phrase(
        12, 60, section_final=True, section_cadence_strength=1.0
    )
    notes = engine.render_phrase(
        plan, root=60, scale=SCALES["C Major"], low=36, high=84
    )
    assert len(notes) == 12
    assert notes[-1] % 12 == 0


def test_section_planning_runs_once_per_nonempty_section_and_marks_its_final_line():
    class SectionSpy(PhraseMelodyEngine):
        def __init__(self):
            super().__init__(seed=34)
            self.sections = []
            self.phrases = []

        def plan_section(
            self, name, line_lengths, register, low, high, form_context=None
        ):
            self.sections.append((name, tuple(line_lengths)))
            return super().plan_section(
                name, line_lengths, register, low, high, form_context=form_context
            )

        def plan_phrase(self, length, register, contour_bias=0.0, **kwargs):
            self.phrases.append(
                {
                    "register": register,
                    "family": kwargs.get("section_plan").family,
                    "line_index": kwargs.get("section_line_index"),
                    "section_final": kwargs.get("section_final"),
                }
            )
            return super().plan_phrase(length, register, contour_bias, **kwargs)

    class SectionParser:
        def parse(self, _lyrics, _phonemizer):
            return FakeDocument(
                sections=[
                    FakeSection(
                        lines=[
                            FakeLine(words=[FakeWord(["a", "ka"])]),
                            FakeLine(words=[FakeWord(["i", "shi"])]),
                        ],
                        name="Verse 1",
                    ),
                    FakeSection(
                        lines=[FakeLine(words=[FakeWord(["a", "ka"])])],
                        name="Chorus",
                    ),
                ]
            )

    processor = HiroUSTProcessor(GeneratorConfig())
    processor.lyric_parser = SectionParser()
    engine = SectionSpy()
    processor._create_melody_engine = lambda: engine
    processor.process_lyrics("fixture")

    assert engine.sections == [("Verse 1", (2, 2)), ("Chorus", (2,))]
    assert [item["section_final"] for item in engine.phrases] == [False, True, True]
    assert engine.phrases[0]["family"] == "verse"
    assert engine.phrases[2]["family"] == "chorus"
    assert engine.phrases[2]["register"] > engine.phrases[0]["register"]


def test_section_final_stepwise_phrase_resolves_to_the_tonic():
    engine = PhraseMelodyEngine(seed=35)
    notes = engine.render_stepwise(
        12, root=60, scale=SCALES["C Major"], low=36, high=84,
        register=60, section_final=True, section_cadence_strength=1.0,
    )
    assert notes[-1] % 12 == 0



def test_whole_song_form_identifies_build_lift_bridge_return_and_final_chorus():
    engine = PhraseMelodyEngine(seed=71)
    names = [
        "Intro", "Verse 1", "Pre-Chorus", "Chorus 1",
        "Verse 2", "Pre-Chorus 2", "Chorus 2", "Bridge",
        "Final Chorus", "Outro",
    ]
    form = engine.plan_form(
        [(name, [10, 10, 10]) for name in names],
        register=60, low=48, high=84, root=60,
        scale=SCALES["Major Pentatonic"],
    )
    sections = form.sections
    assert [section.family for section in sections] == [
        "intro", "verse", "pre_chorus", "chorus", "verse",
        "pre_chorus", "chorus", "bridge", "chorus", "outro",
    ]
    assert sections[2].transition_out == "set_up_chorus"
    assert sections[3].transition_in == "lift"
    assert sections[7].transition_in == "contrast"
    assert sections[8].role == "final_chorus"
    assert sections[8].transition_in == "return"
    assert sections[8].register_shift > sections[3].register_shift
    assert sections[7].cadence_pitch_class == 7
    assert sections[-1].cadence_pitch_class == 0


def test_form_context_keeps_final_chorus_theme_but_expands_its_contour_and_register():
    engine = PhraseMelodyEngine(seed=72)
    names = ["Verse 1", "Chorus", "Bridge", "Final Chorus"]
    form = engine.plan_form(
        [(name, [12, 12]) for name in names],
        register=60, low=48, high=84, root=60,
        scale=SCALES["Major Pentatonic"],
    )
    first_chorus = engine.plan_section(
        "Chorus", [12, 12], 60, 48, 84, form_context=form.sections[1]
    )
    final_chorus = engine.plan_section(
        "Final Chorus", [12, 12], 60, 48, 84, form_context=form.sections[3]
    )
    assert final_chorus.form_role == "final_chorus"
    assert final_chorus.theme_intervals == first_chorus.theme_intervals
    assert final_chorus.line_registers[0] > first_chorus.line_registers[0]
    assert final_chorus.line_contours[0] == "arch"
    assert final_chorus.next_family == ""


def test_plan_form_is_deterministic_for_a_fixed_seed():
    def generate():
        engine = PhraseMelodyEngine(seed=73)
        return engine.plan_form(
            [
                ("Verse 1", [8, 9]),
                ("Chorus", [12, 12]),
                ("Bridge", [7, 8]),
                ("Final Chorus", [12, 12]),
            ],
            register=60, low=48, high=84, root=60,
            scale=SCALES["Major Pentatonic"],
        )
    assert generate() == generate()


def test_processor_plans_entire_form_before_individual_sections():
    class FormSpy(PhraseMelodyEngine):
        def __init__(self):
            super().__init__(seed=74)
            self.form_calls = []
            self.section_calls = []

        def plan_form(self, sections, **kwargs):
            self.form_calls.append(
                tuple((name, tuple(lengths)) for name, lengths in sections)
            )
            return super().plan_form(sections, **kwargs)

        def plan_section(
            self, name, line_lengths, register, low, high, form_context=None
        ):
            self.section_calls.append(
                (name, form_context.role if form_context else None)
            )
            return super().plan_section(
                name, line_lengths, register, low, high, form_context=form_context
            )

    class SongParser:
        def parse(self, _lyrics, _phonemizer):
            return FakeDocument(
                sections=[
                    FakeSection(
                        name="Verse 1",
                        lines=[FakeLine(words=[FakeWord(["a", "ka"])])],
                    ),
                    FakeSection(
                        name="Chorus",
                        lines=[FakeLine(words=[FakeWord(["i", "shi"])])],
                    ),
                    FakeSection(
                        name="Bridge",
                        lines=[FakeLine(words=[FakeWord(["a", "ka"])])],
                    ),
                    FakeSection(
                        name="Final Chorus",
                        lines=[FakeLine(words=[FakeWord(["i", "shi"])])],
                    ),
                ]
            )

    processor = HiroUSTProcessor(GeneratorConfig())
    processor.lyric_parser = SongParser()
    engine = FormSpy()
    processor._create_melody_engine = lambda: engine
    processor.process_lyrics("fixture")
    assert engine.form_calls == [(
        ("Verse 1", (2,)),
        ("Chorus", (2,)),
        ("Bridge", (2,)),
        ("Final Chorus", (2,)),
    )]
    assert engine.section_calls == [
        ("Verse 1", "verse"),
        ("Chorus", "chorus"),
        ("Bridge", "bridge"),
        ("Final Chorus", "final_chorus"),
    ]


def test_section_ending_uses_form_transition_tone_instead_of_always_tonic():
    engine = PhraseMelodyEngine(seed=75)
    form = engine.plan_form(
        [("Verse 1", [12]), ("Chorus", [12])],
        register=60, low=36, high=84, root=60,
        scale=SCALES["Major Pentatonic"],
    )
    verse_plan = engine.plan_section(
        "Verse 1", [12], 60, 36, 84, form_context=form.sections[0]
    )
    phrase = engine.plan_phrase(
        12, 60, section_plan=verse_plan, section_final=True
    )
    notes = engine.render_phrase(
        phrase, root=60, scale=SCALES["Major Pentatonic"], low=36, high=84
    )
    assert notes[-1] % 12 == form.sections[0].cadence_pitch_class == 7


def test_stepwise_section_ending_uses_planned_transition_tone():
    engine = PhraseMelodyEngine(seed=76)
    notes = engine.render_stepwise(
        12, root=60, scale=SCALES["Major Pentatonic"], low=36, high=84,
        register=60, section_final=True, section_cadence_strength=1.0,
        section_cadence_pitch_class=7,
    )
    assert notes[-1] % 12 == 7



def test_stepwise_entry_shift_connects_section_transitions():
    baseline_engine = PhraseMelodyEngine(seed=77)
    lifted_engine = PhraseMelodyEngine(seed=77)
    baseline = baseline_engine.render_stepwise(
        8, root=60, scale=SCALES["C Major"], low=36, high=84,
        register=60,
    )
    lifted = lifted_engine.render_stepwise(
        8, root=60, scale=SCALES["C Major"], low=36, high=84,
        register=60, entry_shift=4.0,
    )
    assert lifted[0] > baseline[0]


def test_word_pause_is_shorter_than_line_pause():
    class LineGroupedParser:
        def parse(self, _lyrics, _phonemizer):
            return FakeDocument(
                sections=[
                    FakeSection(
                        lines=[
                            FakeLine(words=[FakeWord(["a"]), FakeWord(["a"])]),
                            FakeLine(words=[FakeWord(["a"])]),
                        ]
                    )
                ]
            )

    processor = HiroUSTProcessor(
        GeneratorConfig(base_length=240, length_var=0.0, stretch_prob=0.0)
    )
    processor.lyric_parser = LineGroupedParser()
    notes = get_ustx_notes(processor.process_lyrics("fixture"))

    assert [note["position"] for note in notes] == [0, 360, 840]


def test_empty_leading_section_does_not_add_initial_silence():
    class SectionParser:
        def parse(self, _lyrics, _phonemizer):
            return FakeDocument(
                sections=[
                    FakeSection(lines=[]),
                    FakeSection(lines=[FakeLine(words=[FakeWord(["a"])])]),
                ]
            )

    processor = HiroUSTProcessor(GeneratorConfig())
    processor.lyric_parser = SectionParser()
    notes = get_ustx_notes(processor.process_lyrics("fixture"))

    assert notes[0]["position"] == 0


def test_punctuation_only_word_does_not_add_a_word_pause():
    class PunctuationParser:
        def parse(self, _lyrics, _phonemizer):
            return FakeDocument(
                sections=[
                    FakeSection(
                        lines=[
                            FakeLine(words=[FakeWord(["、"]), FakeWord(["a"])])
                        ]
                    )
                ]
            )

    processor = HiroUSTProcessor(GeneratorConfig())
    processor.lyric_parser = PunctuationParser()
    notes = get_ustx_notes(processor.process_lyrics("fixture"))

    assert [note["position"] for note in notes] == [0]


def test_punctuation_only_line_does_not_add_an_extra_line_pause():
    class PunctuationLineParser:
        def parse(self, _lyrics, _phonemizer):
            return FakeDocument(
                sections=[
                    FakeSection(
                        lines=[
                            FakeLine(words=[FakeWord(["a"])]),
                            FakeLine(words=[FakeWord(["、"])]),
                            FakeLine(words=[FakeWord(["a"])]),
                        ]
                    )
                ]
            )

    processor = HiroUSTProcessor(
        GeneratorConfig(base_length=240, length_var=0.0, stretch_prob=0.0)
    )
    processor.lyric_parser = PunctuationLineParser()
    notes = get_ustx_notes(processor.process_lyrics("fixture"))

    assert [note["position"] for note in notes] == [0, 480]


def test_vowel_extension_probability_changes_vowel_note_length():
    fixed = make_processor(stretch_prob=0.0, length_var=0.0, base_length=480)
    extended = make_processor(stretch_prob=1.0, length_var=0.0, base_length=480)

    assert fixed._note_length("a", random.Random(7)) == 480
    assert extended._note_length("a", random.Random(7)) > 480


def test_quarter_tone_mode_is_serialized_and_repeatable_in_ustx():
    processor = make_processor(quartertone_mode=True, seed=41)
    first = processor.process_lyrics("fixture")
    second = processor.process_lyrics("fixture")

    notes = get_ustx_notes(first)
    assert first == second
    assert any(note.get("tuning", 0) != 0 for note in notes)


def test_classic_ust_quarter_tone_uses_pitch_bend():
    writer = USTWriter("test", 120)
    writer.add_note(
        length=480,
        lyric="あ",
        note_num=60.5,
        pre_utter=0,
        voice_overlap=0,
        intensity=80,
        envelope="0,10,35,0,100,100,0",
    )

    output = writer.finalize()
    assert "NoteNum=60" in output
    assert "PBY=25" in output


def test_ustx_quarter_tone_uses_native_tuning_and_keeps_phoneme_offsets():
    writer = USTXWriter("test", 120)
    writer.add_note(
        length=480,
        lyric="あ",
        note_num=60.5,
        pre_utter=25,
        voice_overlap=10,
        intensity=80,
        envelope="0,10,35,0,100,100,0",
    )

    note = get_ustx_notes(writer.finalize())[0]
    assert note["tone"] == 60
    assert note["tuning"] == 50
    assert note["phoneme_overrides"] == [
        {"index": 0, "preutterDelta": 25.0, "overlapDelta": 10.0}
    ]


def test_ustx_expression_recognizes_japanese_vowels():
    assert _is_vowel("あ")
    assert _is_vowel("か")
    assert _is_vowel("きゃ")
    assert not _is_vowel("ん")


def test_katakana_yoon_keeps_small_kana_during_conversion():
    assert convert_lyrics("キャ") == "きゃ"
    assert HiroUSTGenerator().hiragana_to_romaji("キャ") == ["kya"]


def test_long_vowel_mark_repeats_the_preceding_vowel():
    assert HiroUSTGenerator().hiragana_to_romaji("コーヒー") == [
        "ko",
        "o",
        "hi",
        "i",
    ]



def test_piano_roll_preview_keeps_ustx_quarter_tones():
    writer = USTXWriter("test", 120)
    writer.add_note(
        length=480,
        lyric="あ",
        note_num=60.5,
        pre_utter=0,
        voice_overlap=0,
        intensity=80,
        envelope="",
    )

    notes = notes_from_output(writer.finalize(), "ustx")
    assert notes[0].tone == 60.5


def test_piano_roll_preview_keeps_classic_ust_quarter_tones():
    writer = USTWriter("test", 120)
    writer.add_note(
        length=480,
        lyric="あ",
        note_num=60.5,
        pre_utter=0,
        voice_overlap=0,
        intensity=80,
        envelope="",
    )

    notes = notes_from_output(writer.finalize(), "ust")
    assert notes[0].tone == 60.5
