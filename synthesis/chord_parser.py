"""
synthesis/chord_parser.py
Parse chord symbols into arpeggiated NoteEvents.

Supports: Am, G, Cmaj7, D7, Bdim, Faug, Em7, Bm7b5, etc.

Chord voicings for piano (default) use mid-register octave 4.
"""

from __future__ import annotations
import re
from core.note_formats import NoteEvent, Track, midi_to_hz, scientific_to_midi

# Semitone intervals above root for each chord quality
CHORD_INTERVALS: dict[str, list[int]] = {
    # Triads
    'maj':   [0, 4, 7],
    'min':   [0, 3, 7],
    'dim':   [0, 3, 6],
    'aug':   [0, 4, 8],
    # Seventh chords
    'maj7':  [0, 4, 7, 11],
    'min7':  [0, 3, 7, 10],
    '7':     [0, 4, 7, 10],     # dominant 7th
    'dim7':  [0, 3, 6, 9],
    'hdim7': [0, 3, 6, 10],     # half-diminished (m7b5)
    'm7b5':  [0, 3, 6, 10],
    'minmaj7': [0, 3, 7, 11],
    'aug7':  [0, 4, 8, 10],
    # Suspended
    'sus2':  [0, 2, 7],
    'sus4':  [0, 5, 7],
    '7sus4': [0, 5, 7, 10],
    # Extensions
    'add9':  [0, 4, 7, 14],
    'madd9': [0, 3, 7, 14],
    '6':     [0, 4, 7, 9],
    'm6':    [0, 3, 7, 9],
    '9':     [0, 4, 7, 10, 14],
    'maj9':  [0, 4, 7, 11, 14],
    'm9':    [0, 3, 7, 10, 14],
    '11':    [0, 4, 7, 10, 14, 17],
    '13':    [0, 4, 7, 10, 14, 17, 21],
}

# Aliases mapping common notation to canonical keys
QUALITY_ALIASES: dict[str, str] = {
    'M':    'maj',  'ma':   'maj', 'Maj':  'maj', 'MA':   'maj',
    'm':    'min',  'mi':   'min', 'Min':  'min', 'MI':   'min',
    '-':    'min',
    'o':    'dim',  '°':    'dim', 'O':    'dim',
    '+':    'aug',  'aug7': 'aug7',
    'Δ':    'maj7', 'Δ7':   'maj7',
    'ø':    'hdim7','ø7':   'hdim7',
    '△7':   'maj7',
}

NOTE_NAMES = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']
FLAT_TO_SHARP = {'Db':'C#','Eb':'D#','Fb':'E','Gb':'F#','Ab':'G#','Bb':'A#','Cb':'B'}


def _parse_root_and_quality(symbol: str) -> tuple[str, str]:
    """Extract (root_name, quality_string) from a chord symbol.

    Examples:
        'Am'    -> ('A', 'min')
        'G7'    -> ('G', '7')
        'Cmaj7' -> ('C', 'maj7')
        'F#m7'  -> ('F#', 'min7')
        'Bbdim' -> ('Bb', 'dim')
    """
    m = re.match(r'^([A-G][#b]?)(.*)', symbol.strip())
    if not m:
        raise ValueError(f'Cannot parse chord symbol: {symbol!r}')
    root = m.group(1)
    quality_raw = m.group(2).strip()

    # Normalize root
    root = FLAT_TO_SHARP.get(root, root)

    # Map quality string
    quality = _resolve_quality(quality_raw)
    return root, quality


def _resolve_quality(raw: str) -> str:
    """Normalize quality string to a key in CHORD_INTERVALS."""
    if raw == '' or raw.lower() == 'maj' or raw == 'M':
        return 'maj'
    if raw in ('m', 'min', 'mi', '-'):
        return 'min'
    # Check aliases first
    if raw in QUALITY_ALIASES:
        return QUALITY_ALIASES[raw]
    # Common shorthand: 'm7', 'maj7', etc.
    # Normalize m -> min prefix
    normalized = re.sub(r'^m(?=[^a])', 'min', raw)
    if normalized in CHORD_INTERVALS:
        return normalized
    if raw in CHORD_INTERVALS:
        return raw
    # Fallback: try lowercased
    if raw.lower() in CHORD_INTERVALS:
        return raw.lower()
    raise ValueError(
        f'Unknown chord quality: {raw!r}. '
        f'Supported: {", ".join(sorted(CHORD_INTERVALS.keys()))}'
    )


def chord_to_midi_notes(symbol: str, octave: int = 4) -> list[int]:
    """Convert a chord symbol to a list of MIDI note numbers.

    Args:
        symbol: Chord symbol like 'Am', 'G7', 'Cmaj7', 'F#m7b5'
        octave: Root octave (default 4 = middle register)

    Returns:
        List of MIDI note numbers.
    """
    root, quality = _parse_root_and_quality(symbol)
    root_idx = NOTE_NAMES.index(root)
    root_midi = (octave + 1) * 12 + root_idx
    intervals = CHORD_INTERVALS.get(quality, CHORD_INTERVALS['maj'])
    return [root_midi + interval for interval in intervals]


def parse_chord_sequence(
    chord_text: str,
    beats_per_chord: float = 4.0,
    octave: int = 4,
    instrument: str = 'piano',
    bpm: float = 120.0,
    arpeggiate: bool = True,
    arp_duration: float = 0.25,
) -> Track:
    """Parse a space-separated chord sequence into a Track.

    Args:
        chord_text:      Space-separated chords: 'Am G C F'
        beats_per_chord: Duration of each chord in beats.
        octave:          Root octave for chord voicing.
        instrument:      Target instrument name.
        bpm:             Tempo.
        arpeggiate:      If True, spread chord tones over arp_duration each.
                         If False, emit all notes at the same start_beat.
        arp_duration:    Duration of each arpeggiated note in beats.

    Returns:
        Track with arpeggiated or block chord NoteEvents.
    """
    chords = chord_text.strip().split()
    notes: list[NoteEvent] = []
    beat = 0.0

    for chord_sym in chords:
        try:
            midi_notes = chord_to_midi_notes(chord_sym, octave=octave)
        except ValueError as e:
            print(f'Warning: {e} — skipping {chord_sym}')
            beat += beats_per_chord
            continue

        if arpeggiate:
            arp_beat = beat
            for i, midi in enumerate(midi_notes):
                # Each note sustains until the end of the chord so it sounds
                # like a sustained harp strum rather than tiny blips.
                note_dur = max(arp_duration, beats_per_chord - i * arp_duration)
                notes.append(NoteEvent(
                    pitch_hz=midi_to_hz(midi),
                    duration_beats=note_dur,
                    velocity=0.75,
                    start_beat=arp_beat,
                    raw_input=chord_sym,
                ))
                arp_beat += arp_duration
        else:
            # Block chord: all notes at same beat
            for midi in midi_notes:
                notes.append(NoteEvent(
                    pitch_hz=midi_to_hz(midi),
                    duration_beats=beats_per_chord,
                    velocity=0.75,
                    start_beat=beat,
                    raw_input=chord_sym,
                ))

        beat += beats_per_chord

    notes.sort(key=lambda n: n.start_beat)

    return Track(
        track_id=f'{instrument}_chords',
        instrument_type=instrument,
        notes=notes,
        bpm=bpm,
    )


def chord_info(symbol: str) -> dict:
    """Return info about a chord symbol for display."""
    root, quality = _parse_root_and_quality(symbol)
    midi_notes = chord_to_midi_notes(symbol)
    from core.note_formats import midi_to_scientific
    return {
        'symbol':    symbol,
        'root':      root,
        'quality':   quality,
        'intervals': CHORD_INTERVALS.get(quality, []),
        'notes':     [midi_to_scientific(m) for m in midi_notes],
        'midi':      midi_notes,
    }
