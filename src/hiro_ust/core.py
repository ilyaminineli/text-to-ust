"""Public core API for Hiro UST."""

from __future__ import annotations

import random

from .config import GeneratorConfig, HiroConfig
from .converter import HiroUSTGenerator, Phonemizer
from .generator import USTWriter
from .generator.ustx_writer import USTXWriter
from .lyrics import LyricParser
from .melody import SCALES
from .melody.intone_utils import get_intone_settings
from .melody.phrase_engine import MelodyPolicy, PhraseMelodyEngine


class HiroUSTProcessor:
    """Parse -> furigana -> phonemize -> phrase melody -> serialize."""

    def __init__(self, config: GeneratorConfig | None = None):
        self.config = config or GeneratorConfig()
        self.generator = HiroUSTGenerator()
        self.phonemizer = Phonemizer()
        self.lyric_parser = LyricParser()
        self.melody = self._create_melody_engine()

    def process_lyrics(
        self, lyrics: str, project_name: str = "Hiro_Main", output_format: str = "ustx"
    ) -> str:
        if output_format not in {"ust", "ustx"}:
            raise ValueError("output_format must be 'ust' or 'ustx'")
        doc = self.lyric_parser.parse(lyrics, self.phonemizer)
        self.melody = self._create_melody_engine()
        rng = random.Random(self.config.seed + 17)
        pitch_rng = random.Random(self.config.seed + 31)
        writer = (
            USTWriter(project_name, self.config.tempo)
            if output_format == "ust"
            else USTXWriter(project_name, self.config.tempo)
        )
        has_document_notes = False
        for section in doc.sections:
            section_has_notes = False
            section_gap_pending = has_document_notes
            for line_index, line in enumerate(section.lines):
                line_has_notes = False
                line_gap_pending = line_index > 0
                for word in line.words:
                    phonemes = [p for p in word.phonemes if p not in "。、！？,，…"]
                    if not phonemes:
                        continue

                    if section_gap_pending:
                        writer.add_rest(self.config.base_length * 2)
                        section_gap_pending = False
                    elif line_gap_pending:
                        if section_has_notes:
                            writer.add_rest(self.config.base_length)
                        line_gap_pending = False

                    if line_has_notes:
                        writer.add_rest(
                            max(HiroConfig.MIN_NOTE_LEN, self.config.base_length // 2)
                        )
                    scale = SCALES[self.config.scale]
                    register = max(
                        self.config.range_low,
                        min(self.config.range_high, self.config.effective_root_key + int(scale[0])),
                    )
                    if self.config.lyrical_mode:
                        plan = self.melody.plan_phrase(max(2, len(phonemes)), register)
                        pitches = self.melody.render_phrase(
                            plan,
                            root=self.config.effective_root_key,
                            scale=scale,
                            low=self.config.range_low,
                            high=self.config.range_high,
                        )
                    else:
                        pitches = self.melody.render_stepwise(
                            len(phonemes),
                            root=self.config.effective_root_key,
                            scale=scale,
                            low=self.config.range_low,
                            high=self.config.range_high,
                            register=register,
                        )
                    if self.config.quartertone_mode:
                        pitches = [
                            self._add_quartertone(pitch, pitch_rng)
                            for pitch in pitches
                        ]
                    for phoneme, pitch in zip(phonemes, pitches):
                        length = self._note_length(phoneme, rng)
                        if phoneme == "っ":
                            writer.add_small_tsu(
                                self.config.effective_root_key, length=min(60, length)
                            )
                        else:
                            writer.add_note(
                                length=length,
                                lyric=self.generator.romaji_to_hiragana(phoneme),
                                note_num=pitch,
                                pre_utter=self.config.pre_utterance,
                                voice_overlap=self.config.voice_overlap,
                                intensity=self.config.intensity_base,
                                envelope=self.config.envelope,
                            )
                        line_has_notes = True
                        section_has_notes = True
                        has_document_notes = True
        return writer.finalize()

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
