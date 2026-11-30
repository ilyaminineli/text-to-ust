# Hiro UST — Composition Engine Roadmap

This roadmap separates completed infrastructure from musical systems that still need to be composed, connected and evaluated. A module existing in the package does not mean its behavior is already active in the default lyric-generation path.

## Milestone status

### M1 — Canonical score and musical timeline: implemented

- Format-independent Score, ScoreNote, ScoreSection, TempoChange and TimeSignature models.
- Tick-to-bar/beat conversion and grid quantization.
- A validated monophonic score is retained as HiroUSTProcessor.last_score after generation.
- Both classic UST and USTX writers expose a consistent tick position.
- USTX key-signature and time-signature metadata are derived from the configured tonic and meter.

### M2 — Meter-aware rhythmic allocation: initial implementation

- OR-Tools CP-SAT selects quantized note durations while preserving a phrase's target duration.
- Word pauses are represented in the planner's timeline rather than hidden from its position calculations.
- Content-word boundaries can receive a soft preference for beat/eighth-note pulse positions.
- Small-tsu notes can be fixed to a short duration.
- A deterministic non-solver fallback is available.
- The core processor uses this mode by default; meter_aware_rhythm=False retains the original free-duration path.

Still needed: explicit mora-weight and vowel-length models, phrase-level rhythmic templates, punctuation-aware breathing, rests inside phrases, ties, syncopation profiles and full-bar/section rhythm planning. The present planner fits desired note lengths to a grid; it is not yet a complete prosody engine.

### M3 — Harmonic planning: foundation implemented

- HarmonyPlanner uses music21 to turn Roman-numeral progressions into timed chord events.
- Chord pitch classes and chord membership can be queried at any tick.
- Key-signature accidental counts are available for USTX metadata.

Still needed: connect harmonic events to note-candidate scoring, choose progressions from section roles, support modulation, plan cadences from actual harmony, and provide optional chord/backing tracks. The current default melody renderer is still monophonic and does not yet consume HarmonyPlan when choosing pitches.

### M4 — Melody constraints and voice-leading: existing engine plus next integration

The current phrase/form planner remains responsible for phrase contours, interval motifs, section families and broad register changes. The next version should expose candidate notes to a whole-phrase optimizer, combining:

- chord-tone and scale-tone rewards;
- bounded leaps and post-leap recovery;
- comfortable tessitura and climax headroom;
- contour and melodic-skeleton constraints;
- transition costs between section and phrase boundaries;
- explicit cadential targets.

OR-Tools should optimize a compact set of structural note positions first. Passing notes and ornamentation should be realized only after the skeleton is stable.

### M5 — Motif and thematic development: next

Extend interval-only motif memory into reusable pitch/rhythm objects. Support exact return, transposition, rhythmic augmentation/diminution, contour-preserving variation, phrase expansion and final-chorus development. Repeated lyrics should be able to reuse an identifiable musical phrase while allowing controlled variation.

### M6 — Vocal expression and rendered-audio validation: initial adapters

- USTX serialization uses ruamel.yaml.
- The OpenJTalk adapter exposes pronunciation and available accent/mora fields without silently replacing the existing Kuroshiro/Kuromoji pipeline or changing the Presamp phoneme alphabet.
- analyze_rendered_audio() uses librosa to measure rendered audio duration, RMS, zero-crossing rate, median voiced F0 and voiced-frame ratio.

Still needed: phrase-level dynamics curves, singer-profile-aware articulation, deliberate breath planning, expression-contour generation, UTAU/OpenUtau render automation and reference-based vocal quality checks.

### M7 — Interchange and validation: initial implementation

- MIDI export from the canonical score using Mido.
- USTX remains the detailed vocal-project export and retains note tuning and voicebank-specific data.
- Regression tests cover score validation, meter calculations, rhythmic constraints, harmony events, serialization metadata, MIDI export and language adapter behavior.

MIDI export is a reference interchange path and rounds fractional pitches to semitones. It is not a replacement for USTX.

## Dependency responsibilities

| Package | Responsibility |
|---|---|
| music21 | Keys, Roman numerals, chord construction and harmonic analysis |
| ortools | CP-SAT rhythmic allocation and future melody optimization |
| ruamel.yaml | YAML 1.2 USTX serialization |
| mido | Standard MIDI export |
| pyopenjtalk | Optional Japanese pronunciation/accent analysis |
| librosa | Analysis of rendered audio |
| NumPy | Numerical operations and audio-analysis arrays |

The project keeps Python 3.10 compatibility. The librosa requirement is constrained below 1.0 because the 1.x release line requires Python 3.12 or newer at the time this roadmap was written.

## Engineering principles

1. Musical decisions belong in composition modules, not file writers or UI widgets.
2. Every generated event has an explicit tick position and duration.
3. Rhythm, pitch, harmony and expression must be independently inspectable and regenerable.
4. Constraints should express musical priorities, not force every phrase into one formula.
5. Randomness must remain seeded and reproducible.
6. Automated tests validate structure and constraints; musical quality still requires listening to rendered voicebank output.
