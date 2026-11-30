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
Phrase melody planning
  ↓
Note timing and pitch selection
  ↓
UST / USTX serialization
```

The serializer should handle file-format fields. It should not make linguistic or melody decisions.

## Main components

### `analyzer/`

`JapaneseAnalyzer` uses the repository's Kuroshiro/Kuromoji bridge and bundled dictionary to obtain Japanese readings. The lyric parser receives tokens with surface form, reading, lemma, part of speech, kanji and punctuation flags, and source offsets.

If the bridge is unavailable, the analyzer has a fallback path. Check the reported backend when comparing readings: fallback output may not match the bundled analyzer.

### `converter/`

Normalizes Japanese text and converts kana or supported Romaji forms to UTAU phonemes. The mora trie uses longest-match parsing for combinations such as `きゃ` and `しょ`.

### `data/`

Contains static data used by the converter and melody code, including mora mappings and scale presets.

### `lyrics.py`

Splits input into section headings and whitespace-separated lyric units, sends the units for reading analysis, and attaches the resulting phonemes. The current parser creates one lyric word per whitespace-separated unit.

### `melody/`

Contains the phrase melody engine and scale definitions. The phrase engine chooses a contour and an interval pattern for each phrase plan, then selects pitches from the configured scale and MIDI range. It keeps a small list of interval patterns for possible reuse during the same run.

In the current processor, a phrase plan is created for each lyric unit. This is narrower than planning across a complete sung line or section.

### `generator/`

Writes the generated notes as UST or USTX. Keep UST-specific fields and serialization here rather than in the analyzer or melody modules.

### `voice/`

Contains voice-related ranges, presets, and phonetic utilities. Voicebank-specific behavior should be passed through explicit configuration rather than added as unrelated special cases.

### `ui/`

The PySide6 interface owns the main window, menus, settings, file dialogs, lyric editor, and piano-roll preview. It calls the processor; generation rules should stay outside the widgets.

## Reproducibility

The phrase engine uses a seeded random generator. The processor also uses a seeded generator for note lengths. When debugging a change, keep the input and seed fixed so that output differences are easier to inspect.

## Japanese lyric handling

The parser accepts section headings in square brackets and splits lyric lines at whitespace. Each resulting unit is sent to the Japanese analyzer. Its reading is then passed to the mora-aware phonemizer.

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
- long-vowel mark: `ー`

Punctuation is retained in the parsed lyric data. The current processor filters punctuation out of the phoneme list before writing notes; punctuation does not yet determine rests or expression.

## Phrase engine

A `PhrasePlan` stores a contour, length, register, and interval sequence. The engine uses the configured scale and MIDI bounds to choose pitches for that plan. If a previous interval pattern has a compatible length, the engine may reuse it.

The processor currently calls `plan_phrase` for each whitespace-separated lyric unit. It does not yet plan one continuous melody phrase across a whole line or section.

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

UST stores integer note numbers. Pitch bends are represented separately in the output format where supported.

## Testing

The repository currently has no checked-in `tests/` directory. Useful regression cases for future tests include:

1. kana and Romaji conversion
2. yōon and small-tsu handling
3. kanji readings with and without the Node.js bridge
4. fixed-seed generation
5. scale and MIDI-range constraints
6. UST/USTX output parsing

Golden output fixtures can help detect unintended changes, but generated results should be reviewed musically as well as syntactically.

## Development notes

The UI and processor are separate, but some controls currently represent planned or partially wired behavior. Before documenting a setting as active, trace it from the widget into `GeneratorConfig` and then into the generation code.

The next architectural improvement is to define explicit note and phrase data structures shared between planning, expression, preview, and serialization. That would make it easier to add line-level phrase planning without putting those decisions in the writers.
