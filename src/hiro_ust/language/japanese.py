"""Optional OpenJTalk-backed Japanese phonology inspection.

The existing Kuroshiro/Kuromoji analyzer remains Hiro's lyric-reading source.
This adapter exposes OpenJTalk's pronunciation output as an additional,
explicitly selectable backend; its phoneme alphabet is not silently fed into
the Presamp phonemizer.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OpenJTalkToken:
    surface: str
    pronunciation: str
    accent: int | None = None
    mora_count: int | None = None


@dataclass(frozen=True)
class OpenJTalkReading:
    text: str
    kana: str
    phonemes: tuple[str, ...]
    tokens: tuple[OpenJTalkToken, ...] = ()


class OpenJTalkAnalyzer:
    """Lazy adapter around pyopenjtalk, so import failures stay actionable."""

    @staticmethod
    def _backend():
        try:
            import pyopenjtalk
        except ImportError as exc:
            raise RuntimeError(
                "pyopenjtalk is not installed; install the Japanese phonology dependencies"
            ) from exc
        return pyopenjtalk

    def analyze(self, text: str) -> OpenJTalkReading:
        normalized = str(text).strip()
        if not normalized:
            return OpenJTalkReading(text="", kana="", phonemes=())

        backend = self._backend()
        kana = str(backend.g2p(normalized, kana=True)).strip()
        phoneme_text = str(backend.g2p(normalized, kana=False)).strip()
        tokens: list[OpenJTalkToken] = []

        frontend = getattr(backend, "run_frontend", None)
        if callable(frontend):
            for item in frontend(normalized) or ():
                if not isinstance(item, dict):
                    continue
                tokens.append(
                    OpenJTalkToken(
                        surface=str(item.get("string", "")),
                        pronunciation=str(item.get("pron", "")),
                        accent=(
                            int(item["acc"])
                            if item.get("acc") is not None
                            else None
                        ),
                        mora_count=(
                            int(item["mora_size"])
                            if item.get("mora_size") is not None
                            else None
                        ),
                    )
                )

        return OpenJTalkReading(
            text=normalized,
            kana=kana,
            phonemes=tuple(phoneme_text.split()),
            tokens=tuple(tokens),
        )


__all__ = ["OpenJTalkAnalyzer", "OpenJTalkReading", "OpenJTalkToken"]
