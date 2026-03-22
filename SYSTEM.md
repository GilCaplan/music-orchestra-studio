# System Architecture — Music Orchestra Studio

This document explains the full system flow: how data moves from user input through synthesis to audio output, how the web UI communicates with the backend, and how each major subsystem is structured.

---

## High-Level Architecture

```
Browser (Single-Page App)
        │
        │  REST / JSON  (HTTP)
        ▼
Flask Server  (app.py)
        │
        ├─── OrchestraEngine  (core/orchestra.py)
        │         │
        │         ├─── Track / NoteEvent  (core/note_formats.py)
        │         └─── Instrument instances  (instruments/*)
        │                    │
        │                    └─── synthesizer.py  (waveform math)
        │
        ├─── Synthesis helpers  (synthesis/*)
        │         ├─── chord_parser.py
        │         ├─── tab_parser.py
        │         ├─── midi_parser.py
        │         ├─── song_builder.py
        │         ├─── ai_composer.py   →  Ollama (local LLM)
        │         └─── ai_music_gen.py  →  MusicGen (HuggingFace)
        │
        └─── Audio files  (exports/, /tmp/)
                    │
                    └─── Served via GET /audio/<filename>
```

---

## Data Model

### NoteEvent (core/note_formats.py)

The atomic unit of music. Every note or rest in the system is a `NoteEvent`:

```python
@dataclass
class NoteEvent:
    pitch_hz: float        # frequency in Hz; 0.0 = rest
    duration_beats: float  # length in quarter-note beats
    velocity: float        # speed multiplier: 1.0 = normal, 2.0 = 2× faster
    start_beat: float      # absolute position within the track (beats from 0)
    is_rest: bool          # True for silent notes
    raw_input: str         # original text (e.g. "C4", "60", "Do4") — preserved for display
    volume: float          # loudness gain 0.0–1.0, applied per-note during render
```

**velocity** controls playback speed, not loudness. A note with `velocity=2.0` has its `duration_beats` halved before synthesis, making it play at double speed (staccato). **volume** is the per-note loudness multiplier applied to the rendered audio chunk before mixing.

### Track (core/note_formats.py)

A sequence of NoteEvents for one instrument instance:

```python
@dataclass
class Track:
    track_id: str              # unique: "piano_1", "violin_2"
    instrument_type: str       # "piano", "violin", etc.
    notes: List[NoteEvent]
    bpm: float                 # quarter-note beats per minute
    volume: float              # track-level master fader (mixed at orchestra level)
    pan: float                 # -1.0 (left) to 1.0 (right)
    reverb: float              # 0.0–1.0 wet reverb amount
    transpose_semitones: int   # pitch shift applied at render time
    is_active: bool            # mute/unmute
    label: str                 # display name
```

Dynamic attributes (not dataclass fields, set at runtime):
- `_offset_beats` — start offset in the arrangement (drag-to-reposition)
- `selected_tune` — name of the currently loaded preset tune

---

## Note Format Parsing (core/note_formats.py)

Input strings are parsed by `parse_note_sequence(text)` which tokenizes by whitespace and converts each token:

| Format | Example | Detection rule |
|--------|---------|----------------|
| Scientific pitch | `C4`, `D#5`, `Eb3` | Letter + optional accidental + digit |
| MIDI number | `60`, `72` | Pure integer 0–127 |
| Frequency Hz | `440.0` | Float with decimal point |
| Solfège | `Do4`, `Sol` | Matches Do/Re/Mi/Fa/Sol/La/Si/Ti |
| ABC notation | `C`, `d`, `e'`, `C,` | Single letter with optional octave markers |
| Rest | `R`, `_`, `z` | Special token |

Duration override: `C4:2` = C4 for 2 beats. Speed override: `C4:1:2.0` = C4, 1 beat, 2× speed.

---

## Synthesis Pipeline (core/synthesizer.py + instruments/)

### Per-Note Render Flow

```
NoteEvent
    │
    ▼
instrument.render_note(note, track)
    │
    │  Calls the instrument-specific synth function in synthesizer.py:
    │    piano     → synth_piano()      additive harmonics
    │    violin    → synth_violin()     vibrato + harmonics + bow noise
    │    cello     → synth_cello()      darker violin variant
    │    flute     → synth_flute()      sine + breath noise + vibrato
    │    saxophone → synth_saxophone()  rich harmonics + reed transient
    │    trumpet   → synth_trumpet()    bright harmonics + brassy attack
    │    guitar    → synth_guitar()     Karplus-Strong
    │    bass      → synth_bass()       Karplus-Strong (warmer)
    │    drums     → synth_drums()      kick/snare/hi-hat composites
    │
    ▼
float32 numpy array  (mono, SAMPLE_RATE = 44100 Hz)
```

### Track Render Flow (core/orchestra.py: render_track)

```
Track
    │
    ├── For each NoteEvent:
    │       1. transpose_note(note, track.transpose_semitones)    # semitone shift
    │       2. Scale duration_beats by 1/velocity                 # speed multiplier
    │       3. instrument.render_note(note, track)                # synthesize chunk
    │       4. chunk *= note.volume                               # per-note loudness
    │       5. output[start_sample:end_sample] += chunk           # accumulate
    │
    ├── apply_reverb(output, track.reverb)                        # convolution reverb
    │
    └── peak normalize to 0.95                                    # prevent clipping
        │
        ▼
    mono float32 array
```

### Orchestra Mix Flow (core/orchestra.py: mix_tracks)

```
{ track_id: mono_array, ... }
    │
    ├── For each track:
    │       _mono_to_stereo(audio, track.pan)    # constant-power panning
    │       stereo *= track.volume               # apply track fader
    │       mix_buffer += stereo                 # sum into stereo buffer
    │
    └── peak normalize mix to 0.92
        │
        ▼
    stereo float32 array  shape (N, 2)
        │
        ▼
    WAV file  (16-bit PCM, 44100 Hz, stereo)
```

---

## Web Server (app.py)

The Flask server is stateful — it holds a single `OrchestraEngine` instance per process (stored as `g._engine` on the Flask app context via `get_engine()`). All REST endpoints read/write this shared engine.

### Startup

```python
app = Flask(__name__)
get_engine()       # initializes OrchestraEngine, adds default piano_1 track
get_instruments()  # instantiates all 9 instrument objects, caches them
```

### Session State

State lives in `OrchestraEngine.tracks` — a dict of `{track_id: Track}`. Tracks persist across requests (in-memory) until the server restarts. The `clips/` directory provides named snapshots (save/load session state as JSON).

### Key Endpoint Groups

**Track management**
```
POST /api/tracks/add             create new track (default notes from tunes.py)
DELETE /api/tracks/<id>          remove track
POST /api/track/<id>/duplicate   deep-copy track including notes and dynamic attrs
POST /api/track/<id>/clear       empty notes array
PUT  /api/track/<id>/notes       replace notes from JSON payload
GET  /api/track/<id>/notes       return notes as JSON (used by piano roll load)
POST /api/settings               update volume/pan/reverb/bpm/transpose/is_active
```

**Rendering**
```
POST /api/orchestra              render all active tracks → exports/orchestra.wav
POST /api/track/<id>/render      render single track solo → WAV
GET  /audio/<filename>           serve WAV files from exports/ and /tmp/
```

**Synthesis input**
```
POST /api/synth   { type: "chord"|"tab"|"notes"|"midi_text", data, bpm, instrument }
POST /api/midi    multipart file upload → parse MIDI → add tracks
```

**AI generation**
```
POST /api/generate   { prompt, mode, instruments, duration_bars, tempo, key }
POST /api/musicgen   { prompt, mode, duration, temperature }
```

**Arrangement / Timeline**
```
GET /api/arrangement    per-beat note density for every track (heatmap data)
POST /api/track/<id>/shift   { beats }   update _offset_beats for visual repositioning
```

---

## Frontend Architecture (web/static/)

The frontend is a vanilla JS single-page app. No framework. State is held in three JS objects:

```
tracks      {}    mirror of server track state (fetched from /api/tracks)
timeline    Timeline instance    canvas arrangement view
pianoRoll   PianoRoll instance   canvas note editor (null when closed)
```

### app.js — Orchestration Layer

All user actions go through `app.js`:
- `addTrack()` → POST /api/tracks/add → update `tracks` → `refreshTimeline()`
- `playOrchestra()` → POST /api/orchestra → `setPlayer()` → `refreshTimeline()`
- `saveAndRenderTrack()` → PUT /api/track/.../notes → `playOrchestra()`
- `saveNotesOnly()` → PUT /api/track/.../notes → `refreshTimeline()`
- `generateSong()` → POST /api/generate → reload tracks → `playOrchestra()`
- `generateAudio()` → POST /api/musicgen → `setPlayer()` for three players

**Real-time arrangement sync**: Piano roll's `onChange` callback calls `syncTimelineFromNotes(trackId, notes)` which computes note density locally (no server call) and immediately calls `timeline.updateTrack()`. This means the arrangement heatmap updates as you draw notes.

### PianoRoll class (piano_roll.js)

Canvas-based MIDI-style editor. Key design points:
- All note state is in `this.notes[]` — plain JS objects matching the `NoteEvent` JSON schema
- Local undo/redo stack (`this._history`, `this._future`) independent of server
- `defaultVelocity` and `defaultVolume` set the attributes for newly placed notes
- `onChange(notes)` fires on every mutation — used for live arrangement sync
- `onSelect(note)` fires on click — populates the "Selected Note" panel in the DOM
- `onDirty()` fires on any edit — shows the unsaved-changes indicator

### Timeline class (timeline.js)

Canvas-based arrangement view. Key design points:
- `setData(arrangement)` replaces all track data and re-renders
- `updateTrack(tid, partial)` merges a partial update into one track and re-renders (used for live sync)
- `bindAudio(audioEl, bpm)` hooks into an `<audio>` element; starts a `requestAnimationFrame` loop when the audio plays to animate the playhead at ~60 fps
- `setZoom(factor)` scales `beatWidth` and re-renders for zoom in/out (0.25×–8×)
- Right-click fires `onTrackContext(tid, x, y)` → `showArrangementMenu()` in app.js

---

## AI Composition Flow

### Ollama (synthesis/ai_composer.py)

```
User prompt + opts (instruments, tempo, key, duration_bars, existing_context)
    │
    ▼
Build user message string
    │
    ▼
POST http://localhost:11434/api/chat
    model: llama3.2
    format: json
    system prompt: strict JSON schema with example + rules
    │
    ▼
Parse JSON response → { bpm, key, description, tracks: [...] }
    │
    ├── role == "chords"  → chord_parser.py → arpeggiated NoteEvents
    ├── role == "melody"  → _notes_array_to_events() → NoteEvents
    ├── role == "bass"    → _notes_array_to_events() → NoteEvents
    └── role == "rhythm"  → drums.build_track() → drum pattern NoteEvents
                                │
                                └── _loop_notes_to_fill() if pattern < target duration
    │
    ▼
{ track_id: Track, ... }  returned to app.py
    │
    ▼
app.py adds tracks to engine, calls /api/orchestra to render mix
```

Generation modes (controlled by `mode` field):
- `add` — appends new tracks to the existing session
- `extend` — builds `existing_context` string from current tracks, passes to LLM so it generates complementary parts
- `replace` — clears `engine.tracks` before adding new tracks

### MusicGen (synthesis/ai_music_gen.py)

```
User prompt + duration + temperature
    │
    ▼
Load facebook/musicgen-small (or -medium) via HuggingFace transformers
    (model cached to disk on first run)
    │
    ▼
Enhance prompt: append "...all instruments playing consistently, full Ns arrangement..."
    │
    ▼
MusicgenForConditionalGeneration.generate()
    max_new_tokens = duration * 50
    │
    ▼
audio_values numpy array  (1D float32)
    │
    ▼
exports/musicgen_<timestamp>.wav
```

Mix modes:
- `new` — standalone WAV
- `mix` — render orchestra → load both WAVs → pad to same length → weighted sum → save
- `append` — render orchestra → concatenate orchestra + generated → save

---

## Chord Parser (synthesis/chord_parser.py)

Converts chord symbol strings like `"Am7 Dm7 G7 Cmaj7"` into arpeggiated NoteEvents.

```
"Am7"
    │
    ▼
Regex parse:  root="A", quality="m", extensions=["7"]
    │
    ▼
Build interval set (semitones from root):  [0, 3, 7, 10]  (minor triad + ♭7)
    │
    ▼
Transpose to pitch Hz for each interval
    │
    ▼
Arpeggiate: each note gets duration = beats_per_chord / len(notes)
            placed sequentially within the chord's time slot
    │
    ▼
NoteEvent[]
```

---

## Guitar Tab Parser (synthesis/tab_parser.py)

```
"e|0-2-3-5-7|
 B|1-3-------|"
    │
    ▼
Split into string lines, identify string number from leading letter
    │
    ▼
Parse fret numbers, map fret + open-string MIDI → pitch Hz
    │
    ▼
Assign beat positions (columns = equal time slices)
    │
    ▼
NoteEvent[]
```

---

## MIDI Import (synthesis/midi_parser.py)

Requires `music21`. Parses standard MIDI files:

```
song.mid
    │
    ▼
music21.converter.parse()
    │
    ├── Extract tempo (BPM) from TempoIndication events
    ├── For each Part:
    │       instrument name → map to supported instrument type
    │       Note/Rest events → NoteEvent (pitch_hz, duration_beats, start_beat)
    │
    ▼
List[Track]  (one per MIDI part)
```

---

## Audio Serving

Generated audio lives in `exports/` (persistent across restarts) and `/tmp/` (ephemeral per-track renders). Files are served by:

```
GET /audio/<filename>
    │
    ├── Check exports/<filename>
    ├── Check /tmp/<filename>
    └── Return file with Content-Type: audio/wav

Cache-busting: frontend appends ?t=<timestamp> to every URL so browsers
never serve stale audio after re-render.
```

---

## Per-Note Velocity vs Volume

These two per-note attributes are intentionally distinct:

| Attribute | Range | Effect | Visual |
|-----------|-------|--------|--------|
| `velocity` | 0.1–8.0 | Speed multiplier — scales `duration_beats` before synthesis | No visual change |
| `volume` | 0.0–1.0 | Loudness gain — multiplied into the audio chunk during render | Note opacity in piano roll |

**velocity = 2.0**: note synthesized at half its written duration (very staccato).
**velocity = 0.5**: note synthesized at double its written duration (very legato).
**volume = 0.5**: note rendered at 50% amplitude; quieter relative to other notes in the track. After the track-level peak normalize, relative volumes are preserved.

---

## Reverb Implementation (core/synthesizer.py: apply_reverb)

Convolution reverb using an exponentially-decaying noise impulse response:

```python
decay = np.exp(-3.0 * t / reverb_time)
ir = noise * decay                   # impulse response
wet = scipy.signal.fftconvolve(signal, ir)[:len(signal)]
output = (1 - amount) * dry + amount * wet
```

`reverb_time` scales with the `reverb` parameter (0.0–1.0): short room at 0.1, long hall at 1.0.
