"""
core/note_formats.py
Note format conversion hub.

Supported input formats:
  - Scientific pitch:  C4, D#4, Eb5, F#3
  - MIDI number:       60  (integer 0-127)
  - Frequency Hz:      440.0  (float with decimal point)
  - Solfège:           Do4, Re4, Mi, Sol (octave optional, defaults to 4)
  - ABC notation:      C D E c d e C, D,  (case + commas/apostrophes)
  - Rest:              R  _  z  r
"""

from __future__ import annotations
import math
import re
from dataclasses import dataclass, field, replace
from typing import List

SAMPLE_RATE: int = 44100

# Semitone offsets for note names
_NOTE_SEMITONES: dict[str, int] = {
    'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11
}

# Enharmonic normalization (flat -> sharp equivalent)
_ENHARMONIC: dict[str, str] = {
    'DB': 'C#', 'EB': 'D#', 'FB': 'E',  'GB': 'F#',
    'AB': 'G#', 'BB': 'A#', 'CB': 'B',
    'E#': 'F',  'B#': 'C',
}

# Solfège syllable -> semitone offset from C
_SOLFEGE: dict[str, int] = {
    'DO': 0, 'RE': 2, 'MI': 4, 'FA': 5,
    'SOL': 7, 'LA': 9, 'SI': 11, 'TI': 11,
}

# MIDI number -> note name (sharp spelling)
_MIDI_NAMES: list[str] = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']

# Standard guitar string MIDI numbers (standard tuning E2 A2 D3 G3 B3 E4)
GUITAR_STRINGS: list[int] = [40, 45, 50, 55, 59, 64]  # low E to high E

# Standard bass string MIDI numbers (E1 A1 D2 G2)
BASS_STRINGS: list[int] = [28, 33, 38, 43]


@dataclass
class NoteEvent:
    """Single note in a track timeline."""
    pitch_hz: float          # 0.0 for rests
    duration_beats: float    # in quarter-note beats
    velocity: float = 1.0    # speed multiplier: 1.0 = normal, 2.0 = 2× faster
    start_beat: float = 0.0  # absolute position in track
    is_rest: bool = False
    raw_input: str = ''      # original string, preserved for display
    volume: float = 1.0      # loudness gain 0.0-1.0, applied per-note during render

    def __repr__(self) -> str:
        if self.is_rest:
            return f'Rest({self.duration_beats}b)'
        return f'Note({midi_to_scientific(hz_to_midi(self.pitch_hz))}, {self.duration_beats}b)'


@dataclass
class Track:
    """A sequence of NoteEvents for one instrument instance."""
    track_id: str              # unique: "piano_1", "violin_2"
    instrument_type: str       # "piano", "violin", etc.
    notes: List[NoteEvent] = field(default_factory=list)
    bpm: float = 120.0
    volume: float = 0.8        # master fader 0.0-1.0
    pan: float = 0.0           # -1.0 (L) to 1.0 (R)
    reverb: float = 0.15       # 0.0-1.0
    transpose_semitones: int = 0
    is_active: bool = True
    label: str = ''            # display name

    def total_beats(self) -> float:
        if not self.notes:
            return 0.0
        # Velocity acts as a speed multiplier, scaling the effective duration
        return max(n.start_beat + (n.duration_beats / max(0.05, n.velocity)) for n in self.notes)

    def total_seconds(self) -> float:
        return (self.total_beats() / self.bpm) * 60.0

    def note_start_seconds(self, note: NoteEvent) -> float:
        return (note.start_beat / self.bpm) * 60.0

    def note_duration_seconds(self, note: NoteEvent) -> float:
        return (note.duration_beats / self.bpm) * 60.0


# ---------------------------------------------------------------------------
# Core conversions
# ---------------------------------------------------------------------------

def midi_to_hz(midi: int | float) -> float:
    """Convert MIDI note number to frequency in Hz."""
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def hz_to_midi(hz: float) -> int:
    """Convert frequency in Hz to nearest MIDI note number."""
    if hz <= 0:
        return 0
    return round(69 + 12 * math.log2(hz / 440.0))


def midi_to_scientific(midi: int) -> str:
    """Convert MIDI number to scientific pitch notation (e.g. 60 -> 'C4')."""
    octave = (midi // 12) - 1
    name = _MIDI_NAMES[midi % 12]
    return f'{name}{octave}'


def scientific_to_midi(note: str) -> int:
    """Convert scientific pitch notation to MIDI number.

    Examples: C4->60, D#5->75, Bb3->46, F#2->30, C#->61
    """
    m = re.match(r'^([A-Ga-g])([#b]?)(-?\d)?$', note.strip())
    if not m:
        raise ValueError(f'Invalid scientific notation: {note!r}')
    letter = m.group(1).upper()
    accidental = m.group(2)
    octave = int(m.group(3)) if m.group(3) else 4
    key = letter + accidental.upper()
    key = _ENHARMONIC.get(key, key)
    semitone = _NOTE_SEMITONES[key[0]]
    if len(key) > 1:
        semitone += 1 if key[1] == '#' else -1
    return (octave + 1) * 12 + semitone


def abc_to_midi(note: str) -> int:
    """Convert ABC notation to MIDI number.

    Uppercase = octave 4, lowercase = octave 5.
    Each ',' lowers by one octave; each "'" raises by one octave.
    Prefix '^' = sharp, '_' = flat, '=' = natural.
    """
    s = note.strip()
    # accidental prefix
    accidental = 0
    if s.startswith('^'):
        accidental = 1
        s = s[1:]
    elif s.startswith('_'):
        accidental = -1
        s = s[1:]
    elif s.startswith('='):
        s = s[1:]
    if not s:
        raise ValueError(f'Invalid ABC note: {note!r}')
    letter = s[0]
    if letter.upper() not in _NOTE_SEMITONES:
        raise ValueError(f'Invalid ABC note letter: {note!r}')
    octave = 4 if letter.isupper() else 5
    rest = s[1:]
    octave -= rest.count(',')
    octave += rest.count("'")
    semitone = _NOTE_SEMITONES[letter.upper()] + accidental
    return (octave + 1) * 12 + semitone


def solfege_to_midi(note: str) -> int:
    """Convert solfège syllable to MIDI number.

    Examples: Do4->60, Re4->62, Sol5->79, La->69 (defaults to octave 4)
    """
    m = re.match(r'^(Do|Re|Mi|Fa|Sol|La|Si|Ti)(\d?)$', note.strip(), re.IGNORECASE)
    if not m:
        raise ValueError(f'Invalid solfège: {note!r}')
    syllable = m.group(1).upper()
    octave = int(m.group(2)) if m.group(2) else 4
    semitone = _SOLFEGE[syllable]
    return (octave + 1) * 12 + semitone


# ---------------------------------------------------------------------------
# Format detection
# ---------------------------------------------------------------------------

def detect_format(s: str) -> str:
    """Auto-detect note format. Returns one of:
    'rest', 'midi', 'hz', 'solfege', 'scientific', 'abc'
    Raises ValueError if unknown.
    """
    s = s.strip()
    if s.lower() in ('r', '_', 'z', 'rest'):
        return 'rest'
    if re.match(r'^\d+$', s):
        val = int(s)
        if 0 <= val <= 127:
            return 'midi'
        raise ValueError(f'{s!r} looks like a MIDI number but is out of range 0-127. Use {s}.0 for Hz.')
    if re.match(r'^\d+\.\d+$', s):
        return 'hz'
    if re.match(r'^(Do|Re|Mi|Fa|Sol|La|Si|Ti)\d?$', s, re.IGNORECASE):
        return 'solfege'
    if re.match(r'^[A-Ga-g][#b]?-?\d?$', s):
        return 'scientific'
    if re.match(r'^[\^_=]?[A-Ga-g][,\']*$', s):
        return 'abc'
    raise ValueError(
        f'Unrecognized note format: {s!r}\n'
        'Supported: C4 (scientific), 60 (MIDI), 440.0 (Hz), Do4 (solfège), c (ABC), R (rest)'
    )


def parse_note(s: str, duration_beats: float = 1.0, velocity: float = 0.8) -> NoteEvent:
    """Parse any note format string into a NoteEvent.

    Examples:
        parse_note('C4')      -> NoteEvent(261.63 Hz, 1.0 beats)
        parse_note('60')      -> NoteEvent(261.63 Hz, 1.0 beats)
        parse_note('440.0')   -> NoteEvent(440.0 Hz, 1.0 beats)
        parse_note('Do4')     -> NoteEvent(261.63 Hz, 1.0 beats)
        parse_note('c')       -> NoteEvent(523.25 Hz, 1.0 beats)  [ABC octave 5]
        parse_note('R')       -> NoteEvent(rest, 1.0 beats)
    """
    s = s.strip()
    fmt = detect_format(s)
    if fmt == 'rest':
        return NoteEvent(pitch_hz=0.0, duration_beats=duration_beats,
                         velocity=velocity, is_rest=True, raw_input=s)
    if fmt == 'midi':
        hz = midi_to_hz(int(s))
    elif fmt == 'hz':
        hz = float(s)
    elif fmt == 'solfege':
        hz = midi_to_hz(solfege_to_midi(s))
    elif fmt == 'scientific':
        hz = midi_to_hz(scientific_to_midi(s))
    elif fmt == 'abc':
        hz = midi_to_hz(abc_to_midi(s))
    else:
        raise ValueError(f'Unknown format: {fmt}')
    return NoteEvent(pitch_hz=hz, duration_beats=duration_beats,
                     velocity=velocity, raw_input=s)


def parse_note_sequence(text: str, default_duration: float = 1.0,
                         default_velocity: float = 0.8) -> list[NoteEvent]:
    """Parse a space-separated note sequence into NoteEvents with sequential start_beats.

    Supports:
      - Mixed formats: 'C4 D4 60 440.0 Do4 E R G4'
      - Duration override with colon: 'C4:2 D4:0.5 E4:1'
      - Velocity override with at: 'C4:1:0.9 D4:1:0.5'

    Examples:
        parse_note_sequence('C4 D4 E4 G4')
        parse_note_sequence('C4:2 D4:0.5 E4:1 R:0.5')
        parse_note_sequence('Am G C F', ...)  # chord symbols handled by chord_parser
    """
    events: list[NoteEvent] = []
    cursor = 0.0
    for token in text.split():
        parts = token.split(':')
        note_str = parts[0]
        dur = float(parts[1]) if len(parts) > 1 else default_duration
        vel = float(parts[2]) if len(parts) > 2 else default_velocity
        try:
            note = parse_note(note_str, duration_beats=dur, velocity=vel)
        except ValueError as e:
            raise ValueError(f'Error parsing note {note_str!r}: {e}') from e
        note.start_beat = cursor
        events.append(note)
        cursor += dur
    return events


def transpose_note(note: NoteEvent, semitones: int) -> NoteEvent:
    """Return a new NoteEvent shifted by semitones."""
    if note.is_rest or semitones == 0:
        return note
    new_midi = max(0, min(127, hz_to_midi(note.pitch_hz) + semitones))
    return replace(note, pitch_hz=midi_to_hz(new_midi))


def build_sequential_track(
    notes_raw: list[tuple],
    track_id: str,
    instrument_type: str,
    bpm: float = 120.0,
    volume: float = 0.8,
) -> Track:
    """Build a Track from raw (note_str, duration_beats) or (note_str, dur, velocity) tuples."""
    events: list[NoteEvent] = []
    cursor = 0.0
    for item in notes_raw:
        note_str = item[0]
        dur = item[1]
        vel = item[2] if len(item) > 2 else 0.8
        note = parse_note(note_str, duration_beats=dur, velocity=vel)
        note.start_beat = cursor
        events.append(note)
        cursor += dur
    return Track(
        track_id=track_id,
        instrument_type=instrument_type,
        notes=events,
        bpm=bpm,
        volume=volume,
    )
