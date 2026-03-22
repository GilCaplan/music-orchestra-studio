# Music Orchestra Studio

AI-powered music composition and synthesis studio — compose with 9 instruments (piano, violin, cello, flute, saxophone, trumpet, guitar, bass, drums), edit notes in a canvas piano roll, arrange tracks on a visual timeline, and generate music using a local LLM (Ollama) or MusicGen. Export to WAV.

Everything runs locally. No internet required for synthesis or Ollama composition. MusicGen requires a GPU or Apple Silicon for reasonable speed.

---

## Features

### Instruments & Synthesis
- **9 instruments** — piano, violin, cello, flute, saxophone, trumpet, guitar, bass, drums
- **Pure algorithmic synthesis** — no samples, no external audio files; every sound is generated from scratch with numpy
- **82+ preset tunes** spanning classical, jazz, pop, folk, blues, scales, and exercises
- **Multiple instances** of the same instrument (two violins, three cellos, etc.)
- **Per-track controls** — volume, stereo pan, reverb, BPM, and transpose per track

### Piano Roll Editor
- Canvas-based MIDI-style editor — click to add notes, drag to move or resize
- **Speed (velocity)** per note — 1× = normal, 2× = twice as fast (staccato), 0.5× = half speed (legato)
- **Volume** per note — loudness gain 0–100%, reflected visually as note opacity
- Grid quantize (1/16, 1/8, 1/4, 1/2, bar), snap toggle
- Local undo/redo stack, auto-save on edit
- Real-time arrangement sync — arrangement view updates instantly as you edit

### Arrangement Timeline
- Visual density heatmap of notes for every track
- Animated playhead tracking audio playback at ~60 fps
- Zoom slider (0.25× – 8×) for detailed or overview inspection
- Drag tracks left/right to offset their start position
- Right-click context menu — open piano roll, duplicate, repeat ×2, clear notes, delete
- Syncs automatically with the track list (add/remove/edit reflects immediately)

### AI Composition
- **Ollama (LLM)** — describe a style in plain language; generates structured tracks with melody, chords, bass, and drums. Three modes:
  - *Add tracks* — appends new complementary parts to the current session
  - *Extend session* — generates parts that explicitly complement what already exists
  - *Replace all* — clears the session and generates a completely new piece
- **MusicGen** — generates raw audio using Facebook's MusicGen model. Three modes:
  - *New audio* — standalone generation
  - *Mix with orchestra* — blends generated audio into the current orchestra mix
  - *Append after* — concatenates generated audio after the current mix
- Both support tempo, key, duration, and instrument constraints

### Multi-format Note Input
Write notes in any format, freely mixed:

| Format | Examples |
|--------|----------|
| Scientific | `C4`, `D#5`, `Eb3` |
| MIDI number | `60`, `72`, `45` |
| Frequency Hz | `440.0`, `261.63` |
| Solfège | `Do4`, `Re4`, `Sol` |
| ABC notation | `C`, `d`, `e'`, `C,` |
| Rest | `R`, `_` |

Duration: `C4:2` = C4 for 2 beats. Speed override: `C4:1:2.0` = C4, 1 beat, 2× speed.

### Song Synthesis
- **Chord progressions** — `Am G C F`, `Cmaj7 Am7 Dm7 G7`, etc.
- **Guitar tablature** — standard ASCII tab format
- **MIDI import** — convert any MIDI file to editable tracks (requires `music21`)
- **Clip library** — save and recall named session snapshots

### Export & Playback
- WAV export for every track, orchestra mix, and MusicGen output
- In-browser audio playback, no plugin needed
- Per-session clip saving/loading

---

## Requirements

- Python 3.10+
- macOS, Linux, or Windows (PortAudio required for audio playback)

### macOS
```bash
brew install portaudio
```

### Linux
```bash
sudo apt install portaudio19-dev
```

### Windows
PortAudio is bundled with the `sounddevice` wheel — no extra step needed.

---

## Setup

```bash
# 1. Clone
git clone https://github.com/GilCaplan/music-orchestra-studio.git
cd music-orchestra-studio

# 2. Virtual environment (recommended)
python3 -m venv .venv
source .venv/bin/activate      # macOS/Linux
.venv\Scripts\activate         # Windows

# 3. Install dependencies
pip install -r requirements.txt
```

### Optional: AI features

**Ollama (LLM composition)**
```bash
# Install Ollama from https://ollama.com, then:
ollama pull llama3.2
ollama serve
```

**MusicGen (direct audio generation)**
```bash
pip install transformers accelerate
```
MusicGen downloads the model (~1 GB) on first use. Apple Silicon (MPS) and CUDA are both supported; CPU works but is slow.

---

## Running the Web App

```bash
python3 app.py
```

Open **http://localhost:5000** in your browser.

### Environment variables (optional)

Copy `.env.template` to `.env` and edit:

```bash
cp .env.template .env
```

| Variable | Default | Description |
|----------|---------|-------------|
| `DEVICE_TYPE` | auto | MusicGen compute device: `MPS`, `CUDA`, or `CPU` |
| `MODEL_VARIANT` | `small` | MusicGen model size: `small` or `medium` |

---

## Running the CLI

```bash
# List tunes
python3 main.py list
python3 main.py list piano

# Play a tune
python3 main.py play piano fur_elise
python3 main.py play violin canon_in_d --bpm 72

# Play all tracks together
python3 main.py play --all

# Custom notes
python3 main.py notes piano "C4 E4 G4 C5:2"

# Chord synthesis
python3 main.py synth --chords "Am G C F" --bpm 100

# Export to WAV
python3 main.py export piano fur_elise --output fur_elise.wav

# AI compose via Ollama (requires: ollama serve + ollama pull llama3.2)
python3 main.py compose "slow jazz trio" --bars 8 --tempo slow
python3 main.py compose "upbeat reggae" --bars 16 --output reggae.wav
python3 main.py compose "baroque counterpoint" --instruments piano violin cello

# AI audio via MusicGen (requires: pip install transformers accelerate)
python3 main.py musicgen "jazz piano with walking bass" --duration 15
python3 main.py musicgen "electronic ambient pads" --duration 30 --output ambient.wav
```

---

## Project Structure

```
music-orchestra-studio/
├── main.py                    # CLI entry point
├── app.py                     # Flask web server + all REST endpoints (~1600 lines)
├── requirements.txt
├── .env.template
│
├── core/
│   ├── note_formats.py        # NoteEvent, Track dataclasses; all format conversions
│   ├── synthesizer.py         # Per-instrument waveform synthesis (numpy)
│   └── orchestra.py           # Multi-track render, mix, pan, reverb, WAV export
│
├── instruments/
│   ├── base_instrument.py     # Abstract BaseInstrument
│   ├── piano/                 # piano.py + tunes.py
│   ├── violin/                # violin.py + tunes.py
│   ├── cello/                 # cello.py + tunes.py
│   ├── flute/                 # flute.py + tunes.py
│   ├── saxophone/             # saxophone.py + tunes.py
│   ├── trumpet/               # trumpet.py + tunes.py
│   ├── guitar/                # guitar.py + tunes.py
│   ├── bass/                  # bass.py + tunes.py
│   └── drums/                 # drums.py + patterns.py
│
├── synthesis/
│   ├── tab_parser.py          # Guitar tab → NoteEvents
│   ├── chord_parser.py        # Chord symbols → NoteEvents (arpeggiated)
│   ├── midi_parser.py         # MIDI files → Tracks
│   ├── song_builder.py        # Auto-detect input type and build tracks
│   └── ai_composer.py         # Ollama LLM → structured tracks
│   └── ai_music_gen.py        # MusicGen → raw audio WAV
│
├── interface/
│   ├── cli.py                 # argparse CLI
│   └── ui.py                  # Rich + prompt_toolkit terminal UI
│
└── web/
    ├── templates/index.html   # Single-page app (HTML + inline JS hooks)
    └── static/
        ├── style.css
        ├── app.js             # All UI logic, API calls, state management
        ├── piano_roll.js      # Canvas-based piano roll editor class
        └── timeline.js        # Canvas-based arrangement timeline class
```

---

## Synthesis Methods

| Instrument | Algorithm |
|---|---|
| Piano | Additive: 8 harmonics, per-harmonic exponential decay independent of note length |
| Violin | Phase-integrated vibrato (single fund_phase), 10 harmonics, bow noise, ADSR |
| Cello | Same as violin with darker harmonic profile and lower register |
| Flute | Sine-dominant + breathy noise layer + slow delayed vibrato |
| Saxophone | Rich sawtooth harmonics + reed buzz transient |
| Trumpet | Bright harmonics + brassy attack transient |
| Guitar | Karplus-Strong plucked string (ring buffer averaging) |
| Bass | Karplus-Strong with higher damping (warmer tone) |
| Drums | Kick = swept sine decay; Snare = noise + sine; Hi-hat = high-pass noise |

Orchestra mixing: per-track volume gain → stereo pan (constant-power) → convolution reverb → peak normalize.

---

## REST API (selected endpoints)

```
GET  /api/instruments                       all instruments and preset tunes
GET  /api/tracks                            current track list and state
POST /api/tracks/add    { instrument }      add a new track
DELETE /api/tracks/<id>                     remove a track

GET  /api/track/<id>/notes                  get notes for a track
PUT  /api/track/<id>/notes  { notes }       replace notes for a track
POST /api/track/<id>/duplicate              duplicate a track
POST /api/track/<id>/clear                  clear all notes

POST /api/orchestra  { bpm }                render all active tracks → WAV
POST /api/settings   { track_id, ... }      update volume/pan/reverb/bpm/transpose

POST /api/generate   { prompt, ...opts }    Ollama LLM composition
POST /api/musicgen   { prompt, ...opts }    MusicGen audio generation

GET  /api/arrangement                       per-track note density for timeline
POST /api/synth      { type, data, bpm }    synthesize from chords/tab/notes
POST /api/midi       { file }               import MIDI file

GET  /audio/<filename>.wav                  serve generated audio
```

Full API documentation: see [SYSTEM.md](SYSTEM.md).
