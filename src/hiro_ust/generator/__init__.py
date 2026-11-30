"""UST/USTX output and note-level generation utilities."""

from .ust_strings import (
    UST_HEADER_TEMPLATE,
    REST_NOTE_TEMPLATE,
    SMALL_TSU_TEMPLATE,
    NOTE_BLOCK_TEMPLATE,
    TRACK_END,
)
from .note_generator import NoteGenerator, PitchBendCalculator, EnvelopeCalculator


class USTWriter:
    """Serialize note/rest events to classic UST text."""

    def __init__(self, project_name: str, tempo: float):
        self.lines = []
        self.note_id = 0
        self.project_name = str(project_name)
        self.tempo = float(tempo)
        self.position = 0
        self._pitch_note_ids = []
        self._write_header()

    def _write_header(self) -> None:
        self.lines.append(
            UST_HEADER_TEMPLATE.format(tempo=self.tempo, project_name=self.project_name)
        )

    def add_rest(self, length: int) -> None:
        length = max(0, int(length))
        self.lines.append(
            REST_NOTE_TEMPLATE.format(note_id=self.note_id, length=length)
        )
        self.note_id += 1
        self.position += length

    def add_small_tsu(self, root_key: int, length: int = 60) -> None:
        length = max(1, int(length))
        self._pitch_note_ids.append(self.note_id)
        self.lines.append(
            SMALL_TSU_TEMPLATE.format(
                note_id=self.note_id, length=length, root_key=int(root_key)
            )
        )
        self.note_id += 1
        self.position += length

    def add_note(
        self,
        length: int,
        lyric: str,
        note_num: float,
        pre_utter: int,
        voice_overlap: int,
        intensity: int,
        envelope: str,
        pbs: str | int = 0,
        pbw: str | int = 0,
        flags: str = "",
        pby: str | int = 0,
        pbm: str = ",",
    ) -> None:
        """Add a note, converting fractional MIDI pitches into UTAU PBY data."""
        length = max(1, int(length))
        pitch = float(note_num)
        rounded = int(round(pitch))
        fraction = pitch - rounded
        if abs(fraction) > 1e-9 and (pbs == 0 or pbs == "0"):
            pbs = "0;0"
            pbw = "10"
            pby = str(int(round(fraction * 50)))

        self._pitch_note_ids.append(self.note_id)
        self.lines.append(
            NOTE_BLOCK_TEMPLATE.format(
                note_id=self.note_id,
                length=length,
                lyric=lyric,
                note_num=rounded,
                pre_utter=int(pre_utter),
                voice_overlap=int(voice_overlap),
                intensity=int(intensity),
                envelope=envelope,
                flags=flags,
                pbs=str(pbs),
                pbw=str(pbw),
            )
            .replace("PBY=0", f"PBY={pby}")
            .replace("PBM=,", f"PBM={pbm}")
        )
        self.note_id += 1
        self.position += length

    def set_note_pitch(self, note_index: int, pitch: float) -> None:
        """Update an already-written note pitch, including quarter-tone PBY data."""
        index = int(note_index)
        if not 0 <= index < len(self._pitch_note_ids):
            raise IndexError("pitch note index is out of range")
        note_id = self._pitch_note_ids[index]
        header = f"[#{note_id:04d}]"
        start = next(
            (line_index for line_index, line in enumerate(self.lines) if line == header),
            None,
        )
        if start is None:
            raise RuntimeError(f"UST note block {header} was not found")
        end = next(
            (
                line_index
                for line_index in range(start + 1, len(self.lines))
                if self.lines[line_index].startswith("[#")
            ),
            len(self.lines),
        )
        rounded = int(round(float(pitch)))
        fraction = float(pitch) - rounded
        pby = int(round(fraction * 50))
        replacements = {
            "NoteNum=": f"NoteNum={rounded}",
            "PBS=": "PBS=0;0" if pby else "PBS=0",
            "PBW=": "PBW=10" if pby else "PBW=0",
            "PBY=": f"PBY={pby}",
        }
        for line_index in range(start + 1, end):
            for prefix, replacement in replacements.items():
                if self.lines[line_index].startswith(prefix):
                    self.lines[line_index] = replacement
                    break

    def finalize(self) -> str:
        self.lines.append(TRACK_END)
        return "\n".join(self.lines)


__all__ = [
    "USTWriter",
    "NoteGenerator",
    "PitchBendCalculator",
    "EnvelopeCalculator",
    "UST_HEADER_TEMPLATE",
    "REST_NOTE_TEMPLATE",
    "SMALL_TSU_TEMPLATE",
    "NOTE_BLOCK_TEMPLATE",
    "TRACK_END",
]
