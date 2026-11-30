# 響 Hiro UST

**Japanese lyric-to-UTAU project generator.** Hiro converts Japanese lyrics into UST/USTX files, with mora-aware phonemization, seeded melody generation, and a piano-roll preview.

Hiro is intended to give you a first arrangement to edit in UTAU or OpenUtau. It handles lyric conversion and creates note pitches and durations; the result will usually need voicebank-specific tuning.

> Built by Ilya Minin (Eli).

## Run Hiro

### Desktop application

From the repository root:

```bash
python run.py
```

You can also start the GUI with:

```bash
python -m hiro_ust
```

### Generate from the terminal

```bash
python run.py --lyrics-file lyrics.txt --output song.ustx
```

The CLI accepts either `--lyrics` or `--lyrics-file`, and writes USTX by default. Use `--format ust` to write a UST file.

### Build the Windows executable

Install the packaging dependencies:

```bash
python -m pip install -r requirements-dev.txt
python build_exe.py
```

The executable is written to:

```text
dist/Hiro_UST_Generator.exe
```

## Project structure

```text
text-to-ust/
├── README.md
├── pyproject.toml
├── requirements.txt
├── requirements-dev.txt
├── build_exe.py
├── run.py
├── hibiki.ico
├── docs/
│   ├── ARCHITECTURE.md
│   └── PYCHARM.md
├── src/
│   └── hiro_ust/
│       ├── __main__.py
│       ├── cli.py
│       ├── core.py
│       ├── config.py
│       ├── constants.py
│       ├── logger.py
│       ├── analyzer/
│       ├── converter/
│       ├── data/
│       ├── generator/
│       ├── melody/
│       ├── ui/
│       └── voice/
├── tools/
└── vendor/
```

The PySide6 interface is in `ui/`. Lyric parsing, phonemization, melody generation, and UST serialization are implemented in separate modules and can be used without the GUI.

## What it generates

Hiro reads Japanese lyrics in Hiragana or Katakana, and supported Romaji input. It writes UST or USTX notes using:

- mora parsing, including yōon (`きゃ`, `しゅ`, `ちょ`), small tsu (`っ`), and moraic `ん`
- Japanese readings from the bundled Kuroshiro/Kuromoji analyzer when its Node.js bridge is available
- scale-constrained pitches within the configured MIDI range
- phrase contours or a simpler note-by-note mode
- optional reuse of interval motifs
- Tight, Medium, Wide, and Wild movement presets
- seeded note and timing choices
- probabilistic vowel-length extension
- optional quarter-tone notes in UST and USTX

The phrase mode plans one continuous melody across each complete lyric line. Word starts remain internal articulation cues: content words receive a restrained lift, while particles and auxiliaries sit lower. Words keep their shorter timing gaps, but those gaps no longer restart the contour or cadence. Motifs can recur between lines during the same generation, and one cadence decision is made at the line ending, with its strength guided by punctuation. Turn phrase mode off to keep the same line-wide flow with simpler note-by-note movement. Section headings such as `[Verse 1]` and `[Chorus]` are accepted by the lyric parser.

## Install for development

Hiro uses a `src/` package layout. Install the project in editable mode:

```bash
python -m pip install -e .
```

The GUI uses PySide6. The Japanese reading bridge uses the vendored Kuroshiro/Kuromoji files and Node.js. PyInstaller is listed in `requirements-dev.txt`.

## Japanese readings and phonemes

The analyzer converts kanji-containing lyric units to Hiragana readings before phonemization. The editor's **Analyze Lyrics** command parses the current text; **Show Structure** displays each unit's surface form, reading, part of speech, and phonemes.

Examples of mora conversion:

```text
きゃ → kya
しょ → sho
にゃ → nya
っ  → っ
ん  → n
```

The mora trie uses longest-match parsing, so combinations such as `きゃ` are handled as a single unit rather than split into `き` and `ゃ`. Katakana yōon such as `キャ` is converted before its small kana are handled individually. A long-vowel mark (`ー`) repeats the vowel from the preceding phoneme.

The parser keeps the original lyric lines and groups whitespace-separated units under each line. The generator uses a shorter pause between units and a longer pause between lines. Punctuation is retained in the parsed data, but punctuation-specific rests and expression are not yet implemented.

## Melody and preview

The phrase engine chooses one contour and interval pattern for an entire lyric line, then maps pitches to the selected scale and vocal range. Internal word boundaries carry POS-aware articulation cues without splitting the melody into separate word phrases. Line motifs can recur later in the same generation, and punctuation influences the strength of the line-ending cadence.

The **Melody** preview displays note positions, durations, pitches, and lyrics on a piano roll. Select notes with Ctrl, select a range with Shift, or drag across the roll. Use **Play** to hear the full preview or **Play selection** to hear selected notes.

Preview playback is a simple synthesized reference tone written to a temporary WAV file. It is for checking note order and pitch, not for judging the final voicebank sound. Qt Multimedia is used when available; Windows can use its built-in sound playback, and macOS/Linux use `afplay` or `aplay` when present.

## Generation settings

The **Root / transpose note** anchors the selected scale in MIDI space. The low and high note fields limit the pitches that can be used. The movement preset sets the balance of repeats, steps, and larger leaps, their maximum intervals, and how much variation is allowed when choosing between nearby notes.

**Phrase-based melody** plans a contour and interval pattern for each lyric unit. Turn it off for note-by-note movement. **Reuse earlier motifs** lets the phrase engine carry interval patterns between units in the same generation.

**Vowel extension chance** is applied to phonemes ending in a vowel. When selected, the note receives a longer duration. **Quarter-tone pitch** gives eligible notes a deterministic half-semitone offset. UST stores that as pitch-bend data; USTX stores it in the note's cent tuning value.

The random seed controls melody, timing, and quarter-tone choices. The same lyrics, settings, and seed produce the same output, including when the same processor instance is used more than once.

## Current limitations

Hiro creates a draft arrangement; it does not replace manual tuning for a particular voicebank. In the current generation path:

- lyric units are still analyzed individually, but phrase planning is line-level; it does not yet join melody contours across separate input lines
- punctuation is retained during parsing but does not yet drive rests or note expression
- the preview uses simple synthesized tones rather than a UTAU resampler
- Japanese pitch-accent modeling and voicebank-specific phonetic rules are not part of the active phrase engine
- the legacy `voice`, `flat_mode`, `chord_mode`, and `accent` configuration fields are not consumed by the current processor
- USTX preserves preutterance/overlap offsets and pitch tuning, but does not apply the legacy UTAU envelope string; envelope presets are written only to classic UST

## Documentation

- [Architecture and developer guide](docs/ARCHITECTURE.md)
- [PyCharm setup and executable build](docs/PYCHARM.md)

## License

MIT.

## Author

**Ilya Minin (Eli)**
