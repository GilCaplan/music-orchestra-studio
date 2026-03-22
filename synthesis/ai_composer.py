"""
synthesis/ai_composer.py
AI-powered song composition using a local Ollama LLM.

Uses a structured JSON format designed for reliable parsing from small models.
Note sequences are arrays of objects to avoid string-parsing ambiguity.

Requires Ollama running locally (ollama serve) with llama3.2 pulled.
"""

from __future__ import annotations
import json
import re
import warnings
import requests

from core.note_formats import NoteEvent, Track, parse_note_sequence

# ---------------------------------------------------------------------------
# Ollama config
# ---------------------------------------------------------------------------

OLLAMA_URL   = 'http://localhost:11434/api/chat'
OLLAMA_MODEL = 'llama3.2'
TIMEOUT_S    = 120

# ---------------------------------------------------------------------------
# System prompt  (array-of-objects format — more reliable for small models)
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You are a music composition assistant. Output ONLY valid JSON with no comments.

EXACT format required:
{
  "bpm": 100,
  "key": "A minor",
  "description": "one sentence about the piece",
  "tracks": [
    {
      "instrument": "piano",
      "role": "chords",
      "chords": ["Am7", "Dm7", "G7", "Cmaj7", "Am7", "Em7", "F", "E7"],
      "beats_per_chord": 4,
      "volume": 0.75,
      "pan": -0.1,
      "reverb": 0.1
    },
    {
      "instrument": "bass",
      "role": "bass",
      "notes": [
        {"pitch": "A2", "beats": 1}, {"pitch": "C3", "beats": 1},
        {"pitch": "E3", "beats": 1}, {"pitch": "G3", "beats": 1},
        {"pitch": "D2", "beats": 1}, {"pitch": "F3", "beats": 1},
        {"pitch": "A3", "beats": 0.5}, {"pitch": "E3", "beats": 0.5},
        {"pitch": "A2", "beats": 1}, {"pitch": "G2", "beats": 1},
        {"pitch": "E2", "beats": 2}
      ],
      "volume": 0.8,
      "pan": 0.0,
      "reverb": 0.05
    },
    {
      "instrument": "saxophone",
      "role": "melody",
      "notes": [
        {"pitch": "E5", "beats": 2}, {"pitch": "D5", "beats": 1},
        {"pitch": "C5", "beats": 1}, {"pitch": "B4", "beats": 1},
        {"pitch": "A4", "beats": 1}, {"pitch": "C5", "beats": 0.5},
        {"pitch": "B4", "beats": 0.5}, {"pitch": "A4", "beats": 2}
      ],
      "volume": 0.85,
      "pan": 0.1,
      "reverb": 0.1
    },
    {
      "instrument": "drums",
      "role": "rhythm",
      "pattern": "jazz",
      "volume": 0.65,
      "pan": 0.0,
      "reverb": 0.0
    }
  ]
}

RULES:
- instrument must be one of: piano violin cello flute saxophone trumpet guitar bass drums
- role must be one of: chords melody bass rhythm
- Only drums may use role "rhythm"
- chords: provide 6-8 chord symbols as an array
- melody/bass notes: provide 8-12 note objects with varied lengths (0.5, 1, 2 beats) forming a complete musical phrase
- Pitch format: letter + optional sharp/flat + octave: C4 D#5 Gb3 A2 E5
- Bass notes use octave 2-3 only; melody notes use octave 4-5
- drums pattern must be one of: rock jazz waltz march bossa_nova reggae funk
- BPM: slow=65, medium=100, fast=135
- Write 3-4 tracks; if style has rhythm always include drums AND bass
- If a list of instruments is given, ONLY use those instruments
"""

# Valid values for runtime validation
_VALID_INSTRUMENTS = {'piano','violin','cello','flute','saxophone','trumpet','guitar','bass','drums'}
_VALID_PATTERNS    = {'rock','jazz','waltz','march','bossa_nova','reggae','funk'}

# ---------------------------------------------------------------------------
# Ollama call
# ---------------------------------------------------------------------------

def _call_ollama(user_msg: str) -> dict:
    payload = {
        'model':    OLLAMA_MODEL,
        'messages': [
            {'role': 'system', 'content': SYSTEM_PROMPT},
            {'role': 'user',   'content': user_msg},
        ],
        'stream': False,
        'format': 'json',
        'options': {'temperature': 0.7, 'num_predict': 3500},
    }
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=TIMEOUT_S)
    except requests.exceptions.ConnectionError:
        raise RuntimeError('Ollama is not running. Start it with: ollama serve')
    except requests.exceptions.Timeout:
        raise RuntimeError('Ollama timed out. Try a shorter duration or simpler prompt.')

    if resp.status_code != 200:
        raise RuntimeError(f'Ollama returned HTTP {resp.status_code}: {resp.text[:200]}')

    content = resp.json().get('message', {}).get('content', '')

    content = content.strip()
    # Strip any accidental markdown fences
    content = re.sub(r'^```[a-z]*\n?', '', content)
    content = re.sub(r'\n?```$', '', content)

    # Some LLMs prepend/append conversational text. Extract just the JSON object:
    match = re.search(r'\{.*\}', content, re.DOTALL)
    if match:
        content = match.group(0)

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        # Response may be truncated or mangled
        last_brace = content.rfind('}')
        if last_brace != -1:
            try:
                return json.loads(content[:last_brace + 1])
            except json.JSONDecodeError:
                pass
        raise ValueError(
            f'Ollama returned unparseable JSON. '
            f'Try a simpler prompt or shorter duration.\n---\n{content[:300]}'
        )

# ---------------------------------------------------------------------------
# Note/chord builders
# ---------------------------------------------------------------------------

def _notes_array_to_events(notes_list: list) -> list[NoteEvent]:
    """Convert array-of-objects format [{"pitch":"A2","beats":1}, ...] to NoteEvents."""
    events = []
    beat   = 0.0
    for item in notes_list:
        if isinstance(item, dict):
            pitch = str(item.get('pitch', 'R'))
            dur   = float(item.get('beats', 1.0))
        elif isinstance(item, str):
            # Fallback: string format "A2:1"
            parts = item.split(':')
            pitch = parts[0]
            dur   = float(parts[1]) if len(parts) > 1 else 1.0
        else:
            beat += 1.0
            continue

        if pitch.upper() in ('R', '_', 'REST', 'Z'):
            events.append(NoteEvent(pitch_hz=0.0, duration_beats=dur,
                                    start_beat=beat, is_rest=True))
        else:
            # Use existing parser for a single note
            parsed = parse_note_sequence(f'{pitch}:1')
            if parsed:
                n = parsed[0]
                events.append(NoteEvent(pitch_hz=n.pitch_hz, duration_beats=dur,
                                        velocity=0.8, start_beat=beat,
                                        raw_input=pitch))
        beat += dur
    return events


def _build_chord_track(ts: dict, bpm: float, track_id: str) -> Track:
    from synthesis.chord_parser import parse_chord_sequence
    chords_raw = ts.get('chords', ['C', 'G', 'Am', 'F'])
    # Accept both array and string formats
    if isinstance(chords_raw, list):
        chords_str = ' '.join(str(c) for c in chords_raw)
    else:
        chords_str = str(chords_raw)
    beats_per_chord = float(ts.get('beats_per_chord', 4))
    instrument      = ts['instrument']

    track = parse_chord_sequence(
        chords_str, beats_per_chord=beats_per_chord,
        instrument=instrument, bpm=bpm, arpeggiate=True,
    )
    track.track_id = track_id
    return track


def _build_note_track(ts: dict, bpm: float, track_id: str) -> Track:
    notes_raw  = ts.get('notes', [])
    instrument = ts['instrument']

    if isinstance(notes_raw, list):
        notes = _notes_array_to_events(notes_raw)
    else:
        # String fallback
        notes = parse_note_sequence(str(notes_raw))

    if not notes:
        raise ValueError(f'No valid notes for {track_id} from: {notes_raw!r}')

    return Track(track_id=track_id, instrument_type=instrument, notes=notes, bpm=bpm)


def _build_drum_track(ts: dict, bpm: float, track_id: str, duration_bars: int) -> Track:
    from instruments.drums.drums import Drums
    pattern = ts.get('pattern', 'rock')
    if pattern not in _VALID_PATTERNS:
        pattern = 'rock'

    drums   = Drums()
    base    = drums.build_track(pattern, bpm=bpm, track_id=track_id)

    if duration_bars <= 2:
        return base

    beats_per_bar  = 3 if pattern == 'waltz' else 4
    pattern_beats  = 2 * beats_per_bar
    target_beats   = duration_bars * beats_per_bar

    tiled: list[NoteEvent] = []
    offset = 0.0
    while offset < target_beats:
        for n in base.notes:
            new_start = n.start_beat + offset
            if new_start >= target_beats:
                break
            tiled.append(NoteEvent(
                pitch_hz=n.pitch_hz, duration_beats=n.duration_beats,
                velocity=n.velocity, start_beat=new_start,
                is_rest=n.is_rest, raw_input=n.raw_input,
                volume=getattr(n, 'volume', 1.0),
            ))
        offset += pattern_beats

    base.notes = tiled
    return base

# ---------------------------------------------------------------------------
# Spec → tracks
# ---------------------------------------------------------------------------

def _loop_notes_to_fill(notes: list, target_beats: float) -> list:
    """Repeat a note pattern until it fills target_beats."""
    if not notes:
        return notes
    pattern_len = max(n.start_beat + n.duration_beats for n in notes)
    if pattern_len <= 0:
        return notes
    looped = []
    offset = 0.0
    while offset < target_beats:
        for n in notes:
            new_start = n.start_beat + offset
            if new_start >= target_beats:
                break
            looped.append(NoteEvent(
                pitch_hz=n.pitch_hz, duration_beats=n.duration_beats,
                velocity=n.velocity, start_beat=new_start,
                is_rest=n.is_rest, raw_input=n.raw_input,
                volume=getattr(n, 'volume', 1.0),
            ))
        offset += pattern_len
    return looped


def _build_tracks_from_spec(spec: dict, opts: dict) -> dict[str, Track]:
    bpm           = float(spec.get('bpm', 100))
    duration_bars = int(opts.get('duration_bars', 8))
    target_beats  = duration_bars * 4.0
    counters: dict[str, int] = {}
    result:   dict[str, Track] = {}

    for ts in spec.get('tracks', []):
        instrument = str(ts.get('instrument', 'piano')).lower()
        role       = str(ts.get('role', 'melody')).lower()

        if instrument not in _VALID_INSTRUMENTS:
            warnings.warn(f'ai_composer: unknown instrument {instrument!r}, skipping')
            continue

        counters[instrument] = counters.get(instrument, 0) + 1
        track_id = f'{instrument}_{counters[instrument]}'

        try:
            if role == 'chords':
                track = _build_chord_track(ts, bpm, track_id)
            elif role in ('melody', 'bass', 'notes'):
                track = _build_note_track(ts, bpm, track_id)
            elif role == 'rhythm' or instrument == 'drums':
                track = _build_drum_track(ts, bpm, track_id, duration_bars)
            elif 'chords' in ts:
                track = _build_chord_track(ts, bpm, track_id)
            elif 'notes' in ts:
                track = _build_note_track(ts, bpm, track_id)
            else:
                warnings.warn(f'ai_composer: cannot build {track_id} (role={role!r}), skipping')
                continue
        except Exception as exc:
            warnings.warn(f'ai_composer: {track_id} — {exc}')
            continue

        track.volume = float(ts.get('volume', 0.8))
        track.pan    = float(ts.get('pan',    0.0))
        track.reverb = float(ts.get('reverb', 0.1))
        track.bpm    = bpm

        # Loop the pattern to fill the full requested duration
        # (drums already handle this internally; others often get short phrases)
        if instrument != 'drums' and track.total_beats() < target_beats * 0.9:
            track.notes = _loop_notes_to_fill(track.notes, target_beats)

        result[track_id] = track

    return result

# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def compose(prompt: str, opts: dict | None = None) -> tuple[dict[str, Track], dict]:
    """Generate tracks from a natural-language prompt + widget options.

    Returns (tracks, spec) where spec contains bpm/key/description from LLM.
    """
    if opts is None:
        opts = {}

    instruments   = opts.get('instruments', [])
    duration_bars = int(opts.get('duration_bars', 8))
    tempo         = opts.get('tempo', 'medium')
    key           = opts.get('key', 'auto')

    lines = [prompt.strip()]
    if instruments:
        lines.append(f'Use ONLY these instruments: {", ".join(instruments)}.')
    lines.append(f'Length: exactly {duration_bars} bars ({duration_bars * 4} beats in 4/4).')
    tempo_map = {'slow': 'slow (BPM 55-75)', 'medium': 'medium (BPM 90-110)',
                 'fast': 'fast (BPM 125-155)'}
    if isinstance(tempo, str) and tempo in tempo_map:
        lines.append(f'Tempo: {tempo_map[tempo]}.')
    elif str(tempo).isdigit():
        lines.append(f'Tempo: {tempo} BPM.')
    if key and key.lower() != 'auto':
        lines.append(f'Key: {key}.')

    existing_context = opts.get('existing_context', '')
    if existing_context:
        lines.append(f'The session already has these tracks: {existing_context}. Generate NEW complementary parts that fit and enrich this — do NOT duplicate instruments already present unless the user explicitly asks.')

    spec   = _call_ollama(' '.join(lines))
    tracks = _build_tracks_from_spec(spec, opts)

    if not tracks:
        raise ValueError('LLM produced no valid tracks. Try a different prompt.')

    return tracks, spec
