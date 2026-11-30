"""Public core API for Hiro UST."""

from __future__ import annotations

import random

from .composition import RhythmPlanner
from .composition.harmony import HarmonyPlanner
from .config import GeneratorConfig, HiroConfig
from .converter import HiroUSTGenerator, Phonemizer
from .generator import USTWriter
from .generator.ustx_writer import USTXWriter
from .lyrics import LyricParser
from .melody import SCALES
from .melody.intone_utils import get_intone_settings
from .melody.phrase_engine import MelodyPolicy, PhraseMelodyEngine
from .score import Score, ScoreNote, ScoreSection, TimeSignature


class HiroUSTProcessor:
    """Parse -> read -> phonemize -> plan -> realize -> serialize."""

    def __init__(self, config: GeneratorConfig | None = None):
        self.config = config or GeneratorConfig()
        self.generator = HiroUSTGenerator()
        self.phonemizer = Phonemizer()
        self.lyric_parser = LyricParser()
        self.melody = self._create_melody_engine()
        self.last_score: Score | None = None

    @staticmethod
    def _key_metadata(root: int, scale_name: str) -> tuple[str, int]:
        """Derive the conventional key signature from the configured tonic."""
        mode = "minor" if "minor" in str(scale_name).casefold() else "major"
        try:
            from music21 import key as music_key, pitch

            tonic = pitch.Pitch(midi=int(root)).name
            signature = int(music_key.Key(tonic, mode).sharps)
            return f"{tonic} {mode}", signature
        except (ImportError, ValueError, TypeError):
            return "C major", 0

    def process_lyrics(
        self, lyrics: str, project_name: str = "Hiro_Main", output_format: str = "ustx"
    ) -> str:
        if output_format not in {"ust", "ustx"}:
            raise ValueError("output_format must be 'ust' or 'ustx'")
        doc = self.lyric_parser.parse(lyrics, self.phonemizer)
        self.melody = self._create_melody_engine()
        rng = random.Random(self.config.seed + 17)
        pitch_rng = random.Random(self.config.seed + 31)
        meter = TimeSignature(
            self.config.meter_numerator, self.config.meter_denominator
        )
        key_name, key_signature = self._key_metadata(
            self.config.effective_root_key, self.config.scale
        )
        writer = (
            USTWriter(project_name, self.config.tempo)
            if output_format == "ust"
            else USTXWriter(
                project_name,
                self.config.tempo,
                key=key_signature,
                beat_per_bar=meter.numerator,
                beat_unit=meter.denominator,
                resolution=480,
            )
        )
        score = Score(
            name=project_name,
            tempo=self.config.tempo,
            resolution=480,
            meter=meter,
            key_signature=key_name,
        )
        rhythm = RhythmPlanner(
            resolution=score.resolution,
            meter=meter,
            grid_ticks=self.config.rhythm_grid,
            seed=self.config.seed,
        )
        scale = SCALES[self.config.scale]
        base_register = max(
            self.config.range_low,
            min(
                self.config.range_high,
                self.config.effective_root_key + int(scale[0]),
            ),
        )

        prepared_sections = []
        for section in doc.sections:
            prepared_lines = []
            for line in section.lines:
                phrase_words: list[tuple[object, list[str]]] = []
                line_phonemes: list[str] = []
                word_boundaries: list[int] = []
                word_roles: list[str] = []
                for word in line.words:
                    word_phonemes = [
                        phoneme for phoneme in word.phonemes
                        if phoneme not in "。、！？,，…"
                    ]
                    if not word_phonemes:
                        continue
                    if line_phonemes:
                        word_boundaries.append(len(line_phonemes))
                        word_roles.append(getattr(word, "melodic_role", "neutral"))
                    phrase_words.append((word, word_phonemes))
                    line_phonemes.extend(word_phonemes)
                if line_phonemes:
                    prepared_lines.append(
                        (line, phrase_words, line_phonemes, word_boundaries, word_roles)
                    )

            if prepared_lines:
                prepared_sections.append((section, prepared_lines))

        form_plan = self.melody.plan_form(
            [
                (
                    getattr(section, "name", "Main"),
                    [len(item[2]) for item in prepared_lines],
                )
                for section, prepared_lines in prepared_sections
            ],
            register=base_register,
            low=self.config.range_low,
            high=self.config.range_high,
            root=self.config.effective_root_key,
            scale=scale,
        )

        has_document_notes = False
        for section_index, ((section, prepared_lines), form_context) in enumerate(
            zip(prepared_sections, form_plan.sections)
        ):
            if has_document_notes:
                writer.add_rest(self.config.base_length * 2)
            section_start = writer.position
            section_name = getattr(section, "name", "Main")

            section_plan = self.melody.plan_section(
                section_name,
                [len(item[2]) for item in prepared_lines],
                base_register,
                self.config.range_low,
                self.config.range_high,
                form_context=form_context,
            )

            for line_index, (
                line, phrase_words, line_phonemes, word_boundaries, word_roles
            ) in enumerate(prepared_lines):
                if line_index:
                    writer.add_rest(self.config.base_length)
                line_register = (
                    section_plan.line_registers[line_index]
                    if section_plan.line_registers else base_register
                )
                is_section_final = line_index == len(prepared_lines) - 1

                if self.config.lyrical_mode:
                    plan = self.melody.plan_phrase(
                        len(line_phonemes),
                        line_register,
                        word_boundaries=word_boundaries,
                        word_roles=word_roles,
                        cadence_strength=self._line_cadence_strength(
                            getattr(line, "punctuation", "")
                        ),
                        section_plan=section_plan,
                        section_line_index=line_index,
                        section_final=is_section_final,
                        section_cadence_strength=section_plan.cadence_strength,
                    )
                    pitches = self.melody.render_phrase(
                        plan,
                        root=self.config.effective_root_key,
                        scale=scale,
                        low=self.config.range_low,
                        high=self.config.range_high,
                    )
                else:
                    pitches = self.melody.render_stepwise(
                        len(line_phonemes),
                        root=self.config.effective_root_key,
                        scale=scale,
                        low=self.config.range_low,
                        high=self.config.range_high,
                        register=line_register,
                        word_boundaries=word_boundaries,
                        word_roles=word_roles,
                        section_final=is_section_final,
                        section_cadence_strength=section_plan.cadence_strength,
                        section_cadence_pitch_class=section_plan.cadence_pitch_class,
                        entry_shift=section_plan.entry_shift,
                    )

                if self.config.quartertone_mode:
                    pitches = [
                        self._add_quartertone(pitch, pitch_rng)
                        for pitch in pitches
                    ]

                raw_lengths = [
                    self._note_length(phoneme, rng) for phoneme in line_phonemes
                ]
                fixed_durations = {
                    index: 60
                    for index, phoneme in enumerate(line_phonemes)
                    if phoneme == "っ"
                }
                pause_ticks = max(
                    HiroConfig.MIN_NOTE_LEN, self.config.base_length // 2
                )
                pause_before = {
                    boundary: pause_ticks for boundary in word_boundaries
                }
                accent_indices = [
                    boundary
                    for boundary, role in zip(word_boundaries, word_roles)
                    if role == "content"
                ]
                if self.config.meter_aware_rhythm:
                    rhythm_plan = rhythm.plan(
                        raw_lengths,
                        start_tick=writer.position,
                        accent_indices=accent_indices,
                        pause_before=pause_before,
                        fixed_durations=fixed_durations,
                        min_duration=60,
                        max_duration=HiroConfig.MAX_NOTE_LEN,
                    )
                    note_lengths = [event.duration for event in rhythm_plan.notes]
                else:
                    note_lengths = raw_lengths

                pitch_index = 0
                note_index = 0
                for word_index, (_, word_phonemes) in enumerate(phrase_words):
                    if word_index:
                        writer.add_rest(pause_ticks)
                    for phoneme in word_phonemes:
                        pitch = pitches[pitch_index]
                        length = note_lengths[note_index]
                        note_position = writer.position
                        accent = note_index in accent_indices
                        pitch_index += 1
                        note_index += 1
                        lyric = self.generator.romaji_to_hiragana(phoneme)
                        if phoneme == "っ":
                            writer.add_small_tsu(
                                self.config.effective_root_key,
                                length=length,
                            )
                            score_pitch = float(self.config.effective_root_key)
                        else:
                            writer.add_note(
                                length=length,
                                lyric=lyric,
                                note_num=pitch,
                                pre_utter=self.config.pre_utterance,
                                voice_overlap=self.config.voice_overlap,
                                intensity=self.config.intensity_base,
                                envelope=self.config.envelope,
                            )
                            score_pitch = float(pitch)
                        score.notes.append(
                            ScoreNote(
                                position=note_position,
                                duration=length,
                                pitch=score_pitch,
                                lyric=lyric,
                                phoneme=phoneme,
                                section_index=section_index,
                                line_index=line_index,
                                accent=accent,
                            )
                        )
            score.sections.append(
                ScoreSection(
                    name=section_name,
                    start_tick=section_start,
                    end_tick=writer.position,
                    index=section_index,
                    family=form_context.family,
                )
            )
            has_document_notes = True

        score.validate()
        self.last_score = score
        return writer.finalize()

    def _line_cadence_strength(self, punctuation: str) -> float:
        """Translate line-ending punctuation into a cadence preference."""
        return {
            "。": 1.0,
            "！": 0.98,
            "!": 0.98,
            "？": 0.88,
            "?": 0.88,
            "…": 0.35,
            "、": 0.45,
            "，": 0.45,
            ",": 0.45,
            ".": 0.8,
        }.get(punctuation, 0.68)

    def _create_melody_engine(self) -> PhraseMelodyEngine:
        settings = get_intone_settings(self.config.intone_level)
        repeat_probability = float(settings.get("repeat", 0.12))
        leap_probability = float(settings.get("large_leap_prob", 0.0))
        step_probability = max(0.0, 1.0 - repeat_probability - leap_probability)
        policy = MelodyPolicy(
            step_probability=step_probability,
            repeat_probability=repeat_probability,
            leap_probability=leap_probability,
            max_step_interval=int(settings.get("leap", 2)),
            max_large_interval=int(settings.get("large_leap", settings.get("leap", 2))),
            temperature=float(settings.get("temperature", 0.48)),
        )
        return PhraseMelodyEngine(
            seed=self.config.seed,
            policy=policy,
            use_motifs=self.config.use_motifs,
        )

    def _add_quartertone(self, pitch: int | float, rng: random.Random) -> float:
        if rng.random() >= 0.5:
            return float(pitch)
        offset = rng.choice((-0.5, 0.5))
        shifted = float(pitch) + offset
        if self.config.range_low <= shifted <= self.config.range_high:
            return shifted
        return float(pitch)

    def _note_length(self, phoneme: str, rng: random.Random) -> int:
        if phoneme == "っ":
            return 60
        char = phoneme[-1:].lower() if phoneme else ""
        is_vowel = char in "aeiou"
        factor = 1.0 if is_vowel else 0.65
        if is_vowel and rng.random() < self.config.stretch_prob:
            factor *= rng.uniform(1.2, 1.6)
        factor *= rng.uniform(
            1.0 - self.config.length_var * 0.35, 1.0 + self.config.length_var * 0.2
        )
        return max(
            HiroConfig.MIN_NOTE_LEN,
            min(HiroConfig.MAX_NOTE_LEN, int(self.config.base_length * factor)),
        )

    def get_supported_scales(self) -> list[str]:
        return list(SCALES)


__all__ = ["HiroUSTProcessor", "GeneratorConfig"]
