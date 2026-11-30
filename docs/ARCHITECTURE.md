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

Contains the phrase melody engine, movement presets, and scale definitions. Phrase mode creates exactly one `PhrasePlan` per non-empty lyric line. It flattens that line into one phoneme sequence while retaining each internal word-start index and a POS-derived role (`content`, `function`, or `neutral`). Content-word starts receive a restrained melodic lift; particles and auxiliaries receive a lower target. Word boundaries therefore shape articulation without restarting contour, motif, or cadence.

The alternative stepwise mode also renders the complete line in one pass and receives the same word-boundary cues, but does not use a contour or motif. The movement preset controls repeat, step, and large-leap probabilities, maximum interval sizes, and candidate-selection temperature. When motif reuse is enabled, complete-line interval patterns are retained and may recur on later lines in the same generation.

The configured root MIDI note anchors the scale offsets. The low and high MIDI values limit the final pitch pool. Consecutive lines are gently connected through the previous line ending, while cadence is considered only at the final note. Line-ending punctuation sets the probability of that cadence decision.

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

## Phrase engine

A `PhrasePlan` stores a contour, length, register, and interval sequence. The engine uses the configured scale and MIDI bounds to choose pitches for that plan. If a previous interval pattern has a compatible length, the engine may reuse it.

The processor calls `plan_phrase` once for each non-empty `LyricLine`, not once per word. It passes cumulative word-start indices and POS roles into the plan. The writer still inserts the shorter word gap between serialized word groups, but the pitch sequence is planned as one continuous phrase before those gaps are written. A single cadence is applied at the end of the line; punctuation changes its strength. Motif memory spans lines within one generation, but not separate generation calls.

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
- one melody plan per line with internal POS-aware word boundaries
- complete-line motif recurrence and single line-ending cadence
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

The next architectural improvement is multi-line section planning, so contours and long-range harmonic/cadential shape can span several lyric lines while preserving the current line and word articulation cues.
