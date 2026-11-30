"""Structured Japanese lyrics with Kuroshiro readings and UTAU phonemes."""

from __future__ import annotations

from dataclasses import dataclass, field

from .analyzer.japanese import (
    AnalyzerToken,
    JapaneseAnalyzer,
    JapaneseAnalysisError,
    contains_kanji,
)


@dataclass
class LyricMorpheme:
    token: AnalyzerToken
    phonemes: list[str] = field(default_factory=list)

    @property
    def surface(self) -> str:
        return self.token.surface

    @property
    def reading(self) -> str:
        return self.token.reading_hiragana or self.token.surface

    @property
    def pos(self) -> str:
        return self.token.pos

    @property
    def is_kanji(self) -> bool:
        return self.token.kanji

    @property
    def is_punctuation(self) -> bool:
        return self.token.punctuation


@dataclass
class LyricWord:
    text: str
    morphemes: list[LyricMorpheme] = field(default_factory=list)
    reading_override: str = ""

    @property
    def reading(self) -> str:
        return self.reading_override or "".join(m.reading for m in self.morphemes)

    @property
    def phonemes(self) -> list[str]:
        # reading_override affects only the displayed/serialized reading.
        # It must NOT erase phonemes already produced from that reading.
        result: list[str] = []
        for morpheme in self.morphemes:
            result.extend(morpheme.phonemes)
        return result

    @property
    def kanji_count(self) -> int:
        return sum(1 for morpheme in self.morphemes if morpheme.is_kanji)

    @property
    def structure(self) -> str:
        return (
            " ".join(
                f"{m.surface}={m.reading or '?'}[{m.pos or '?'}]"
                for m in self.morphemes
                if not m.is_punctuation
            )
            or f"{self.text}={self.reading or '?'}"
        )

    @property
    def melodic_role(self) -> str:
        """Classify a word boundary without treating Japanese as stress-timed."""
        positions = [
            (m.token.pos or "").strip().lower()
            for m in self.morphemes
            if not m.is_punctuation
        ]
        if any(
            pos.startswith(("名詞", "動詞", "形容詞", "副詞"))
            or pos in {"noun", "verb", "adjective", "adverb"}
            for pos in positions
        ):
            return "content"
        if any(
            pos.startswith(("助詞", "助動詞"))
            or pos in {"particle", "auxiliary", "auxiliary verb"}
            for pos in positions
        ):
            return "function"
        return "neutral"


@dataclass
class LyricLine:
    words: list[LyricWord] = field(default_factory=list)
    punctuation: str = ""
    section: str = "Main"

    @property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)


@dataclass
class LyricSection:
    name: str
    lines: list[LyricLine] = field(default_factory=list)


@dataclass
class LyricDocument:
    sections: list[LyricSection] = field(default_factory=list)
    analyzer_backend: str = "fallback"

    @property
    def word_count(self) -> int:
        return sum(
            len(line.words) for section in self.sections for line in section.lines
        )

    @property
    def morpheme_count(self) -> int:
        return sum(
            len(word.morphemes)
            for section in self.sections
            for line in section.lines
            for word in line.words
        )

    @property
    def kanji_word_count(self) -> int:
        return sum(
            1
            for section in self.sections
            for line in section.lines
            for word in line.words
            if word.kanji_count
        )


class LyricParser:
    """Preserve user grouping while using Kuroshiro's sentence reading."""

    def __init__(self, analyzer: JapaneseAnalyzer | None = None):
        self.analyzer = analyzer or JapaneseAnalyzer()

    @staticmethod
    def _split_units(line: str) -> list[str]:
        return [part for part in line.replace("\u3000", " ").split() if part]

    def parse(self, text: str, phonemizer) -> LyricDocument:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("lyrics must be a non-empty string")

        sections: list[LyricSection] = []
        current: LyricSection | None = None
        pending: list[tuple[LyricLine, str]] = []

        for raw in text.splitlines():
            line = raw.strip()
            if not line:
                continue

            if line.startswith("[") and line.endswith("]") and len(line) > 2:
                current = LyricSection(line[1:-1].strip())
                sections.append(current)
                continue

            units = self._split_units(line)
            if not units:
                continue
            if current is None:
                current = LyricSection("Main")
                sections.append(current)
            punctuation = (
                line[-1:] if line.endswith(tuple("。、！？!?…")) else ""
            )
            lyric_line = LyricLine(
                punctuation=punctuation,
                section=current.name,
            )
            current.lines.append(lyric_line)
            pending.extend((lyric_line, unit) for unit in units)

        analyses = self.analyzer.analyze_detailed_many(
            [unit for _, unit in pending]
        )

        for (lyric_line, unit), analysis in zip(pending, analyses):
            reading = analysis.reading or unit

            if contains_kanji(reading):
                raise JapaneseAnalysisError(
                    "Japanese reading still contains Kanji before phonemization: "
                    f"{reading!r} (source: {unit!r})"
                )

            token_readings = [
                token.reading_hiragana or token.surface for token in analysis.tokens
            ]
            if (
                analysis.tokens
                and all(token_readings)
                and all(not contains_kanji(value) for value in token_readings)
                and "".join(token_readings) == reading
            ):
                morphemes = [
                    LyricMorpheme(
                        token=token,
                        phonemes=phonemizer.text_to_phonemes(token_reading),
                    )
                    for token, token_reading in zip(analysis.tokens, token_readings)
                ]
            else:
                # Some fallback analyzers return a whole-word reading but cannot
                # provide reliable morpheme boundaries or per-token readings.
                synthetic = AnalyzerToken(
                    surface=unit,
                    reading=reading,
                    lemma=unit,
                    normalized=unit,
                    pos="",
                    pos_detail="fallback-whole-unit-reading",
                    start=0,
                    end=len(unit),
                    kanji=contains_kanji(unit),
                    kana=not contains_kanji(unit),
                    punctuation=False,
                )
                morphemes = [
                    LyricMorpheme(
                        token=synthetic,
                        phonemes=phonemizer.text_to_phonemes(reading),
                    )
                ]

            word = LyricWord(
                text=unit,
                morphemes=morphemes,
                reading_override=reading,
            )
            lyric_line.words.append(word)

        if not sections:
            sections.append(LyricSection("Main"))

        return LyricDocument(
            sections=sections,
            analyzer_backend=self.analyzer.backend,
        )


__all__ = [
    "LyricDocument",
    "LyricLine",
    "LyricMorpheme",
    "LyricSection",
    "LyricWord",
    "LyricParser",
]
