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
├── requirements-analysis.txt
├── requirements-full.txt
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
│       ├── analysis/
│       ├── composition/
│       ├── score/
│       ├── language/
│       ├── vocal/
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
- optional reuse of interval motifs and recurring section themes
- section-level register and contour development for verses, choruses, pre-choruses, bridges, intros, and outros
- Tight, Medium, Wide, and Wild movement presets
- seeded note and timing choices
- probabilistic vowel-length extension
- optional quarter-tone notes in UST and USTX

The phrase mode plans one continuous melody across each complete lyric line. Word starts remain internal articulation cues: content words receive a restrained lift, while particles and auxiliaries sit lower. Words keep their shorter timing gaps, but those gaps no longer restart the contour or cadence. Above that, a document-level form pass reads every section heading before rendering. It coordinates verse-to-pre-chorus builds, pre-chorus-to-chorus lifts, chorus-to-verse releases, bridge contrasts, and bridge-to-final-chorus returns. Repeated section families retain recognisable interval themes, the final chorus receives a higher register and an expanded contour, and intermediate sections can end on open scale tones that lead into what follows. Only the final section receives the whole-song tonic close. Turn phrase mode off to keep simpler note-by-note movement while retaining form-aware register transitions and cadence targets. Section headings such as `[Verse 1]`, `[Chorus]`, `[Pre-Chorus]`, `[Bridge]`, and `[Final Chorus]` are accepted by the lyric parser.

## Install for development

Hiro uses a src/ package layout. Install the core generator and musical-planning dependencies in editable mode:

```bash
python -m pip install -e .
```

The core installation includes music21 (music theory), OR-Tools (constraint-based rhythmic planning), ruamel.yaml (USTX YAML 1.2 serialization), and Mido (MIDI interchange).

Optional analysis adapters can be installed separately:

```bash
# OpenJTalk pronunciation/accent analysis and librosa rendered-audio analysis
python -m pip install -e ".[analysis]"
```

Or install both optional adapters from requirements files:

```bash
python -m pip install -r requirements-full.txt
```

OpenJTalk builds native components. On systems without a compatible wheel, installing the optional Japanese extra may require a C/C++ compiler, CMake and Cython. The existing Kuroshiro/Kuromoji plus Node.js path remains Hiro's default Japanese reading backend.

For development and packaging:

```bash
python -m pip install -r requirements-dev.txt
```

PyInstaller is listed in requirements-dev.txt.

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

The parser keeps the original lyric lines and groups whitespace-separated units under each line. The generator uses a shorter pause between units and a longer pause between lines. The first meter-aware rhythm pass quantizes note durations to a configurable tick grid and can softly align content-word starts with beat/eighth-note pulses. Punctuation is retained in the parsed data, but punctuation-specific breathing and expression are still future work.

## Composition engine

Hiro now creates a canonical, format-independent score with explicit MIDI pitches, tick positions, durations, sections, tempo and time signature. The generated score is available as `processor.last_score` to downstream analysis and interchange tools.

The rhythmic allocator uses OR-Tools CP-SAT to fit desired mora durations to a quantized phrase duration while respecting short gemination notes and word pauses. Japanese prosody weights vowels, consonant-vowel morae, nasals and gemination differently, and sentence punctuation shapes the pause before the next lyric line. Repeated phoneme phrases can recall both their interval contour and rhythmic proportions; final-chorus returns can be lifted and augmented. After phrase planning, a whole-song optimizer refines the complete score while respecting section cadences and relaxing constraints at phrase boundaries. USTX exports also receive a section-aware dynamics curve shaped around phrase arcs and content-word accents, plus deterministic vibrato on sustained phrase-ending vowels. These systems and their settings are configurable through `GeneratorConfig`:

```python
from hiro_ust import GeneratorConfig, HiroUSTProcessor

config = GeneratorConfig(
    meter_numerator=4,
    meter_denominator=4,
    rhythm_grid=60,
    meter_aware_rhythm=True,
    melody_optimization_enabled=True,
    song_optimization_enabled=True,
    max_preferred_leap=7,
    harmony_progression="I, V, vi, IV",
    harmony_mode="auto",
    expression_planning_enabled=True,
)
processor = HiroUSTProcessor(config)
ustx_text = processor.process_lyrics("[Verse 1]\nこころのうた")
score = processor.last_score
```

When a Roman-numeral progression is configured, timed chord events feed the melody optimizer as a soft chord-tone preference. The optimizer keeps the phrase engine's contour as its starting point, then uses CP-SAT to improve tessitura, melodic leaps, chord alignment and planned cadences. Comfortable range and preferred leap size can be configured independently from the absolute MIDI range. Harmony remains optional; without a progression, the optimizer still applies scale, range and voice-leading constraints. See [the composition roadmap](docs/COMPOSITION_ENGINE_ROADMAP.md) for the implemented milestones and remaining work.

MIDI export is available from a generated canonical score:

```python
from hiro_ust.analysis import write_midi

write_midi(processor.last_score, "song.mid")
```

The optional OpenJTalk adapter is exposed through `hiro_ust.language.OpenJTalkAnalyzer`. The built-in `JapaneseProsodyPlanner` does not require OpenJTalk and currently operates on Hiro's phoneme tokens. It does not silently replace the existing Kuroshiro/Kuromoji reading pipeline or pass OpenJTalk phones into the Presamp phonemizer. Optional librosa analysis is available through `hiro_ust.analysis.analyze_rendered_audio` for rendered WAV/audio files.

## Melody and preview

The form planner analyses the complete section order and assigns each section a role, preceding/following family, transition type, register shift, and scale-tone cadence target. A chorus returning after a bridge is treated as a final-chorus reprise: it keeps the chorus theme while expanding the register and contour. Section plans develop line-by-line register arcs inside those form roles. Phrase planning preserves POS-aware word articulation. Intermediate section endings can use dominant- or subdominant-oriented scale tones to lead into the next section, while the final section resolves to the tonic.

The **Melody** preview displays note positions, durations, pitches, and lyrics on a piano roll. Select notes with Ctrl, select a range with Shift, or drag across the roll. Use **Play** to hear the full preview or **Play selection** to hear selected notes.

Preview playback is a simple synthesized reference tone written to a temporary WAV file. It is for checking note order and pitch, not for judging the final voicebank sound. Qt Multimedia is used when available; Windows can use its built-in sound playback, and macOS/Linux use `afplay` or `aplay` when present.

## Generation settings

The **Root / transpose note** anchors the selected scale in MIDI space. The low and high note fields limit the pitches that can be used. The movement preset sets the balance of repeats, steps, and larger leaps, their maximum intervals, and how much variation is allowed when choosing between nearby notes.

**Phrase-based melody** plans a contour and interval pattern for each lyric line inside the whole-song form and section arcs. Turn it off for note-by-note movement; form-aware register transitions and cadence targets remain active. **Reuse earlier motifs** lets the engine carry line motifs between phrases and retain shared interval themes across repeated section families in the same generation.

**Vowel extension chance** is applied to phonemes ending in a vowel. When selected, the note receives a longer duration. **Quarter-tone pitch** gives eligible notes a deterministic half-semitone offset. UST stores that as pitch-bend data; USTX stores it in the note's cent tuning value.

The random seed controls melody, timing, and quarter-tone choices. The same lyrics, settings, and seed produce the same output, including when the same processor instance is used more than once.

## Current limitations

Hiro creates a draft arrangement; it does not replace manual tuning for a particular voicebank. In the current generation path:

- the harmony planner can generate chord-context events, but those events are not yet integrated into melody pitch-candidate scoring or optional backing-track output
- section families and transitions are inferred from common heading names; custom headings retain their own normalized identity rather than receiving a specialised arrangement profile
- punctuation is retained during parsing and influences line cadence preference, but punctuation-specific breathing and expression are not yet implemented
- the preview uses simple synthesized tones rather than a UTAU resampler
- the OpenJTalk pronunciation/accent adapter is optional and not yet integrated into the active Kuroshiro/Kuromoji-to-Presamp lyric pipeline
- the legacy `voice`, `flat_mode`, `chord_mode`, and `accent` configuration fields are not consumed by the current processor
- USTX preserves preutterance/overlap offsets and pitch tuning, but does not apply the legacy UTAU envelope string; envelope presets are written only to classic UST

## Documentation

- [Architecture and developer guide](docs/ARCHITECTURE.md)
- [Composition engine roadmap](docs/COMPOSITION_ENGINE_ROADMAP.md)
- [PyCharm setup and executable build](docs/PYCHARM.md)

## License

MIT.

## Author

**Ilya Minin (Eli)**

 
## Reawarp interchange

Export the canonical vocal score without installing Reawarp:

```python
from hiro_ust import HiroUSTProcessor
from hiro_ust.score import score_to_interchange

processor = HiroUSTProcessor()
processor.process_lyrics("[Verse 1]\\nこころのうた")
document = score_to_interchange(processor.last_score)
```

The versioned JSON contract preserves rational beat positions, fractional MIDI pitch, Japanese lyric/phoneme metadata and section roles. See [the interchange specification](docs/HIRO_REAWARP_INTERCHANGE.md).
