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

### M3 — Harmonic planning: initial integration implemented

- HarmonyPlanner uses music21 to turn Roman-numeral progressions into timed chord events.
- Chord pitch classes and chord membership can be queried at any tick.
- Optional harmony_progression configuration accepts Roman numerals such as I, V, vi, IV; the progression can loop across the song.
- When a progression is configured, the melody optimizer softly rewards chord tones, with a stronger preference at content-word accents.
- USTX key-signature metadata is derived from the actual tonic implied by the selected scale and root.

Still needed: choose progressions automatically from section roles, support modulation, distinguish structural harmony from passing chords, plan phrase cadences from harmonic function, and provide optional chord/backing tracks. Harmony is currently used as a soft melody-selection preference rather than a full accompaniment or tonal-arrangement engine.

### M4 — Melody constraints and voice-leading: phrase-level optimizer implemented

- The existing phrase/form planner still supplies contour, interval motifs, section families and register targets.
- MelodyConstraintOptimizer uses OR-Tools CP-SAT to select nearby scale pitches while preserving the intended line.
- It penalizes deviations from the generated pitch targets, large melodic leaps, notes outside a comfortable tessitura and repeated use of the absolute range extremes.
- Optional chord events reward chord tones, especially at content-word accents.
- Planned section cadences become hard final-note pitch-class constraints when the target is available in the selected scale.
- A deterministic dynamic-programming fallback is provided when CP-SAT is unavailable or cannot find a solution.
- The optimized phrase ending is carried into the next phrase to preserve transition continuity.

Still needed: joint optimization of the entire song rather than one phrase at a time, explicit post-leap recovery/voice-leading rules, phrase-to-phrase motif constraints inside the optimizer, melodic-skeleton planning, singer-specific phonetic sustain limits and section-aware intensity shaping.

### M5 — Motif and thematic development: next

Extend interval-only motif memory into reusable pitch/rhythm objects. Support exact return, transposition, rhythmic augmentation/diminution, contour-preserving variation, phrase expansion and final-chorus development. Repeated lyrics should be able to reuse an identifiable musical phrase while allowing controlled variation.

### M6 — Vocal expression and rendered-audio validation: initial dynamics pass implemented

- VocalExpressionPlanner builds a bounded part-level dyn curve from section role, phrase arc, content-word accents and section release.
- USTXWriter validates curve expression IDs, monotonic tick positions and expression ranges before writing the part-level curves list.
- Expression planning can be disabled with expression_planning_enabled=False.
- OpenJTalk exposes pronunciation and available accent/mora fields without replacing Kuroshiro/Kuromoji or changing the Presamp phoneme alphabet.
- analyze_rendered_audio() uses librosa to measure rendered audio duration, RMS, zero-crossing rate, median voiced F0 and voiced-frame ratio.

Still needed: singer-profile-aware articulation and phonetic sustain limits, explicit breath planning, note-level dynamics/velocity shaping, pitch-expression and vibrato planning from phrase roles, UTAU/OpenUtau render automation and reference-based vocal quality checks.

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
