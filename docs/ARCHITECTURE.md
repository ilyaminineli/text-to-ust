# Hiro UST — Architecture

Hiro converts Japanese lyric text into UST/USTX note data. The GUI is built with PySide6; the parsing and generation code lives in modules that can also be called from Python.

## Generation pipeline

```text
Lyrics
  ↓
Section and whitespace-unit parsing
  ↓
Japanese reading analysis
  ↓
Mora parsing and phonemization
  ↓
Phrase planning or note-by-note movement
  ↓
Scale/range selection and note timing
  ↓
UST / USTX serialization
```

The serializer should handle file-format fields. It should not make linguistic or melody decisions.

## Main components

### `analyzer/`

`JapaneseAnalyzer` uses the repository's Kuroshiro/Kuromoji bridge and bundled dictionary to obtain Japanese readings. The lyric parser receives tokens with surface form, reading, lemma, part of speech, kanji and punctuation flags, and source offsets.

If the bridge is unavailable, the analyzer has a fallback path. Check the reported backend when comparing readings: fallback output may not match the bundled analyzer.

### `converter/`

Normalizes Japanese text and converts kana or supported Romaji forms to UTAU phonemes. Katakana yōon is mapped before single small kana, and the mora trie uses longest-match parsing for combinations such as `きゃ` and `しょ`. A long-vowel mark (`ー`) is expanded to the vowel at the end of the preceding phoneme.

### `data/`

Contains static data used by the converter and melody code, including mora mappings and scale presets.

### `lyrics.py`

Splits input into section headings, original lyric lines, and whitespace-separated lyric units. It analyzes each unit but keeps the words together on their source line. When analyzer token readings are complete, their surface forms, readings, lemmas, POS tags, and phonemes are preserved for the structure inspector; otherwise the parser falls back to the whole-unit reading.

### `melody/`

Contains the phrase melody engine, movement presets, and scale definitions. The processor first creates one `FormPlan` for the complete document. It classifies section families and assigns sequence roles, previous/next families, transitions, register shifts, and scale-tone cadence targets. A chorus that returns after a bridge (or is explicitly labelled final) becomes a final-chorus reprise, retaining the chorus theme while receiving a higher register and expanded contour. Sections leading into a chorus or pre-chorus can end on open dominant-oriented scale tones; only the final section receives the whole-song tonic close.

The processor then creates one `SectionPlan` for each non-empty lyric section. Common heading families (verse, chorus/refrain/hook, pre-chorus, bridge, intro, outro, and interlude) receive distinct register profiles and line-by-line contour arcs. When motif reuse is enabled, each family retains a shared interval theme so repeated chorus headings can recall the same melodic identity.

Phrase mode then creates exactly one `PhrasePlan` per non-empty lyric line inside its parent section plan. It flattens that line into one phoneme sequence while retaining each internal word-start index and a POS-derived role (`content`, `function`, or `neutral`). Content-word starts receive a restrained melodic lift; particles and auxiliaries receive a lower target. Word boundaries therefore shape articulation without restarting contour, motif, or cadence.

The alternative stepwise mode also renders the complete line in one pass and receives the same word-boundary cues, section register arc, and form-aware cadence target, but does not use a phrase contour or shared section motif. The movement preset controls repeat, step, and large-leap probabilities, maximum interval sizes, and candidate-selection temperature.

language.prosody.py supplies an initial Japanese mora-timing and breathing model. It classifies vowel, consonant-vowel, nasal and geminate phonemes, adjusts desired note durations, and lengthens the pause before a subsequent lyric line according to the previous line's punctuation. This uses the phonemizer's current mora-like ROMAJI tokens; it does not yet perform lexical pitch-accent analysis or long-vowel grouping from the full analyzer output.

composition/motifs.py stores repeated phoneme sequences as reusable interval contours plus relative rhythmic duration patterns. The processor can return those motifs on repeated lyric text. Final-chorus returns are lifted and rhythmically augmented before the whole-song optimizer refines the result. The per-generation event log is exposed as last_motif_events.

The configured root MIDI note anchors the scale offsets. The low and high MIDI values limit the absolute pitch pool; VocalProfile adds a comfortable tessitura and preferred leap size. After the phrase engine renders its contour, MelodyConstraintOptimizer uses OR-Tools CP-SAT to choose nearby scale notes, penalize range extremes and large leaps, softly reward harmony chord tones, and enforce a planned section-end pitch class when available. The optimized phrase ending is written back into melody history so the next phrase connects to the selected note. A deterministic dynamic-programming fallback is available. Intermediate section endings can resolve to open scale tones that prepare the following section; the final section is guided to the tonic.

### `generator/`

Writes the generated notes as UST or USTX. Keep UST-specific fields and serialization here rather than in the analyzer or melody modules.

### `voice/`

Contains voice-related ranges, presets, and phonetic utilities. Voicebank-specific behavior should be passed through explicit configuration rather than added as unrelated special cases.

### `ui/`

The PySide6 interface owns the main window, menus, settings, file dialogs, lyric editor, and piano-roll preview. It calls the processor; generation rules should stay outside the widgets.

## Reproducibility

The processor creates fresh seeded melody, timing, and quarter-tone random generators for each call to `process_lyrics`. Reusing the same processor instance with the same input and settings therefore reproduces the same output.

## Japanese lyric handling

The parser accepts section headings in square brackets. It keeps each source line as a `LyricLine` and splits that line into whitespace-separated `LyricWord` units. Each unit is sent to the Japanese analyzer; its morphemes are preserved when their readings match the complete unit reading.

```text
lyric unit
    ↓
JapaneseAnalyzer
    ↓
Hiragana reading
    ↓
mora-aware phonemizer
    ↓
UTAU phonemes
```

Important Japanese units include:

- ordinary mora: `か`, `し`, `の`
- yōon: `きゃ`, `しゅ`, `ちょ`
- gemination: `っ`
- moraic nasal: `ん`
- long-vowel mark: `ー` (repeats the preceding vowel)

Punctuation is retained in the parsed lyric data. The processor filters punctuation out before writing notes. It inserts a short pause between words and a longer pause between input lines, but punctuation does not yet change those pauses or expression.

## Section and phrase planning

A `FormPlan` stores a `FormSectionPlan` for every non-empty section in document order. Each entry carries the preceding/following section families, transition-in/out labels, register shift, cadence pitch class, and form role such as `final_chorus`. Verse-to-pre-chorus is a build, pre-chorus-to-chorus a lift, chorus-to-verse a release, entry into a bridge a contrast, and bridge-to-final-chorus a return. The final chorus keeps the shared chorus interval theme but is elevated and given a distinct contour arc.

A `SectionPlan` stores the section name/family, line-by-line register targets, line contour sequence, optional shared theme intervals, and its document-level transition context. `Verse 1` and `Verse 2` resolve to the same verse family; repeated chorus headings resolve to the same chorus family. Verse lines develop upward from a lower center, chorus lines occupy a higher register with an internal arc, pre-choruses rise, and bridges/outros contrast or fall. Repeated families reuse their section interval theme when motif reuse is enabled.

A `PhrasePlan` stores one lyric line's contour, length, register, interval sequence, word-boundary metadata, and section-ending state. The processor calls `plan_form` once for the complete document, `plan_section` once for each non-empty section, and `plan_phrase` once for each non-empty `LyricLine`. It passes cumulative word-start indices and POS roles into the phrase plan. The writer still inserts the shorter word gap between serialized word groups, but the pitch sequence is planned as one continuous phrase before those gaps are written. Section-end cadence targets depend on what follows: intermediate sections can close on an open scale tone, while the final section resolves to the tonic. Section and motif memory span one generation call, but not separate generation calls.

## Canonical score, meter and composition services

The active generation path now builds a format-independent Score while writing UST or USTX. It stores note positions, durations, MIDI pitches, lyric/phoneme text, section membership and meter. TickTimeline converts ticks to bar/beat locations. The score is retained as HiroUSTProcessor.last_score for downstream analysis and MIDI export.

GeneratorConfig supports a time-signature numerator/denominator, rhythmic grid and a meter_aware_rhythm switch. Meter-aware rhythm is active by default. It uses OR-Tools CP-SAT to fit desired note lengths to a quantized phrase total, preserves word pauses in the timeline, and softly encourages content-word starts to land on beat or eighth-note pulses. The original duration path remains available by setting meter_aware_rhythm=False.

composition/harmony.py provides a music21-backed Roman-numeral progression planner. GeneratorConfig can optionally specify a progression (for example "I, V, vi, IV"), mode, bars per chord and loop behavior. When present, its timed chord events feed the phrase-level pitch optimizer as a soft chord-tone preference. This still produces a monophonic melody, not accompaniment or automatic harmonic arrangement.

## Language, audio and interchange adapters

- language.OpenJTalkAnalyzer exposes OpenJTalk pronunciation, phonemes and available accent/mora fields. The existing Kuroshiro/Kuromoji reading pipeline remains active by default. OpenJTalk phones are not silently passed into the OpenUtau Presamp phonemizer because their phoneme inventories are not guaranteed to match.
- analysis.write_midi() exports the canonical score as a standard MIDI reference file using Mido. USTX remains the detailed voice-project format; simple MIDI export rounds fractional semitone pitches.
- analysis.analyze_rendered_audio() uses librosa to measure a rendered file's duration, RMS, zero-crossing rate, median voiced F0 and voiced-frame ratio. It is an analysis tool, not a synthesizer.
- generator/ustx_writer.py serializes USTX through ruamel.yaml as YAML 1.2, writes key and time-signature metadata from the score configuration, and validates part-level expression curves before serialization.
- vocal/expression.py creates a bounded part-level dyn curve from the section's form role, phrase-level rise/release, content-word accent points and section ending. expression_planning_enabled=False disables curve generation.
- The same planner creates deterministic per-note vibrato directives for sustained phrase-ending vowels. It excludes nasal/gemination notes, increases vibrato depth modestly for final-chorus endings, and applies the directives through USTXWriter.set_note_vibrato().

The dependency responsibilities and implementation boundaries are tracked in COMPOSITION_ENGINE_ROADMAP.md.

## UST and USTX output

The writers serialize note events into the target format. UST fields include:

- `Length`
- `Lyric`
- `NoteNum`
- `PreUtterance`
- `VoiceOverlap`
- `Intensity`
- `Envelope`
- `PBS`
- `PBW`
- `PBY`
- `PBM`
- `Flags`

Classic UST stores integer note numbers and represents fractional semitones with pitch-bend fields. USTX uses its per-note `tuning` value in cents. The USTX writer also stores preutterance and overlap adjustments as the first phoneme override. The legacy UTAU envelope string is not mapped to USTX.

## Testing

The checked-in regression suite covers:

- scale transposition and MIDI-range limits
- optional motif storage
- stepwise note generation
- movement-preset probabilities and interval limits
- phrase and stepwise pitch bounds
- original line grouping and word-versus-line pause timing
- one document-level form plan, one section plan per non-empty lyric section, and one line plan per non-empty line
- transition labels for verse/pre-chorus/chorus/bridge/final chorus/outro, recurring themes, expanded final-chorus register, and open-to-closed cadence targets
- internal POS-aware word boundaries, complete-line motif recurrence, and softened non-final line cadences
- vowel-extension probability
- repeated fixed-seed generation
- quarter-tone serialization in UST and USTX
- USTX phoneme timing offsets and Japanese vowel detection
- analyzer morpheme/POS preservation
- original line grouping and word-versus-line pause timing

Run it with:

```bash
python -m pip install -r requirements-dev.txt
python -m pip install -e .
pytest -q
```

Generated results still need musical review in UTAU or OpenUtau; the tests check data and control flow, not vocal quality.

## Development notes

The current GUI exposes the settings used by the active processor: tempo, root, scale, MIDI range, base note length, note-length variation, vowel-extension chance, movement preset, motif reuse, phrase/stepwise mode, quarter-tone mode, and output format.

The older `voice`, `flat_mode`, `chord_mode`, and `accent` fields remain in `GeneratorConfig` for compatibility but are not read by the active processor. Preutterance and overlap are passed to classic UST as note fields and to USTX as phoneme deltas. The UTAU envelope string is only used by classic UST.

The next architectural improvement is harmonic and arrangement-aware support around the monophonic melody: actual chord progression planning, key changes/modulation, and optional backing voices. The current form layer plans transitions and scale-tone cadences, not chords or modulation.
