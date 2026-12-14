# Hiro ↔ Reawarp Score Interchange

Hiro and Reawarp remain independent applications. This contract lets Hiro export a canonical vocal score into the event-oriented Reawarp Score boundary without importing Reawarp modules or requiring Reawarp to be installed.

## Contract

- Format: `eli_lab_musical_score`, schema version `1`.
- Time: exact rational quarter-note beats encoded as strings (for example `"5/4"`). Hiro ticks are divided by Hiro's PPQ resolution; do not confuse a denominator beat (e.g. the eighth-note beat in 7/8) with the quarter-note beat used by Reawarp.
- Pitch: MIDI semitone coordinates, including fractional values for tuning.
- Events: one `note` event per Hiro vocal note, on voice `vocal`.
- Japanese metadata: lyric, phoneme, section index, line index and accent remain in event parameters.
- Sections: names, families, roles and exact beat boundaries are exported.
- Tempo: a step tempo map begins at beat zero.
- Velocity: normalized to 0–1 for Reawarp's MusicalEvent model.
- Articulation: small-tsu is tagged as staccato and remains explicitly identified by its phoneme.

## Python API

```python
from hiro_ust import HiroUSTProcessor
from hiro_ust.score.interchange import score_to_interchange

processor = HiroUSTProcessor()
processor.process_lyrics("[Verse 1]\\nこころのうた")
document = score_to_interchange(processor.last_score)
```

Write the resulting mapping as JSON. In Reawarp, the receiving adapter should validate the format/version, turn each event into `reawarp.score.MusicalEvent`, use the rational values directly with `as_fraction`, and retain `parameters` as provenance. Do not route vocal phonemes through Reawarp's ordinary instrument renderer: the event is a symbolic vocal part and should remain available for MIDI/arrangement/score editing.

## Fidelity boundary

The adapter round-trips HIRO's core Score fields. Reawarp-specific automation, sound-object, sonority and orchestration data are not part of the HIRO score and must not be discarded when a Reawarp Score is enriched downstream. Reawarp tempo/meter maps richer than HIRO's current model must be simplified explicitly before import; ambiguous meter changes or fractional ticks are rejected rather than rounded.

## Next integration stage

1. Add the reciprocal adapter in Reawarp, with source schema validation and a dedicated vocal voice role.
2. Add a Reawarp export action for a vocal arrangement that preserves the original Japanese event parameters.
3. Add controlled feedback from Reawarp to HIRO as suggestions/overlays (register, phrase timing, structural density), not silent rewrites of lyric-to-phoneme alignment.
