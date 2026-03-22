"""
synthesis/song_builder.py
High-level song synthesis — auto-detects input type (tab/chord/MIDI)
and builds a set of Tracks ready for the orchestra engine.
"""

from __future__ import annotations
import os
import re
from core.note_formats import Track


def detect_input_type(data: str) -> str:
    """Auto-detect whether data is a tab, chord sequence, or MIDI file path.

    Returns: 'tab', 'chord', 'midi', or 'notes'
    """
    stripped = data.strip()

    # MIDI file
    if os.path.isfile(stripped) and stripped.lower().endswith(('.mid', '.midi')):
        return 'midi'

    # Multi-line with | characters = tab
    lines = stripped.splitlines()
    if len(lines) >= 4 and sum(1 for l in lines if '|' in l) >= 4:
        return 'tab'

    # Single-line digits separated by dashes = simplified tab
    if re.match(r'^[\d\-xX\s]+$', stripped) and '-' in stripped:
        return 'tab_simple'

    # Single-line with | and mostly digits/dashes after it = simplified tab (e.g. "e|0-2-3|")
    if len(lines) == 1 and '|' in stripped:
        after_pipe = stripped.split('|', 1)[1].rstrip('|')
        if re.match(r'^[\d\-xX\s]*$', after_pipe):
            return 'tab_simple'

    # Chord symbols: mostly letter+optional accidental + optional quality
    tokens = stripped.split()
    chord_pattern = re.compile(r'^[A-G][#b]?.*$')
    if tokens and all(chord_pattern.match(t) for t in tokens):
        return 'chord'

    # Otherwise treat as a note sequence
    return 'notes'


def build_from_tab(tab_text: str, bpm: float = 120.0,
                   instrument: str = 'guitar') -> dict[str, Track]:
    """Build tracks from guitar/bass tab text."""
    from synthesis.tab_parser import parse_tab, tab_from_string
    input_type = detect_input_type(tab_text)
    if input_type == 'tab_simple':
        track = tab_from_string(tab_text, instrument=instrument, bpm=bpm)
    else:
        track = parse_tab(tab_text, bpm=bpm, instrument=instrument)
    return {track.track_id: track}


def build_from_chords(chord_text: str, bpm: float = 120.0,
                      instrument: str = 'piano',
                      beats_per_chord: float = 4.0,
                      add_bass: bool = True,
                      add_drums: bool = True) -> dict[str, Track]:
    """Build tracks from a chord sequence.

    Optionally adds a bass root-note track and a basic drum pattern.
    """
    from synthesis.chord_parser import parse_chord_sequence, chord_to_midi_notes
    from core.note_formats import NoteEvent, midi_to_hz, build_sequential_track
    from instruments.drums.patterns import build_drum_pattern

    tracks: dict[str, Track] = {}

    # Main chord instrument (piano/guitar arpeggiation)
    chord_track = parse_chord_sequence(
        chord_text, beats_per_chord=beats_per_chord,
        instrument=instrument, bpm=bpm, arpeggiate=True,
    )
    tracks[chord_track.track_id] = chord_track

    if add_bass:
        # Extract root notes for bass (one note per chord, lower octave)
        bass_notes = []
        beat = 0.0
        for sym in chord_text.strip().split():
            try:
                midis = chord_to_midi_notes(sym, octave=2)  # bass octave
                root_midi = midis[0]
                bass_notes.append(NoteEvent(
                    pitch_hz=midi_to_hz(root_midi),
                    duration_beats=beats_per_chord,
                    velocity=0.85,
                    start_beat=beat,
                    raw_input=sym,
                ))
            except Exception:
                pass
            beat += beats_per_chord
        if bass_notes:
            bass_track = Track(
                track_id='bass_1', instrument_type='bass',
                notes=bass_notes, bpm=bpm, volume=0.85,
            )
            tracks['bass_1'] = bass_track

    if add_drums:
        # Add a basic rock pattern that spans the song length
        total_beats = len(chord_text.strip().split()) * beats_per_chord
        bars_needed = max(2, int(total_beats / 4) + 1)
        from instruments.drums.patterns import build_drum_pattern, _ROCK
        from core.note_formats import midi_to_hz

        beat_events = []
        for bar in range(bars_needed):
            offset = bar * 4
            for midi_note, positions in _ROCK.items():
                for pos in positions:
                    beat_events.append((midi_note, pos + offset))
        beat_events.sort(key=lambda x: x[1])

        drum_notes = []
        for i, (midi_note, beat) in enumerate(beat_events):
            next_beat = beat_events[i+1][1] if i+1 < len(beat_events) else bars_needed * 4
            dur = max(0.125, next_beat - beat)
            drum_notes.append(NoteEvent(
                pitch_hz=midi_to_hz(midi_note),
                duration_beats=dur,
                velocity=0.82,
                start_beat=beat,
                raw_input=str(midi_note),
            ))

        drum_track = Track(
            track_id='drums_1', instrument_type='drums',
            notes=drum_notes, bpm=bpm, volume=0.75,
        )
        tracks['drums_1'] = drum_track

    return tracks


def build_from_midi(midi_path: str,
                    bpm_override: float | None = None) -> dict[str, Track]:
    """Build tracks from a MIDI file."""
    from synthesis.midi_parser import parse_midi_file
    return parse_midi_file(midi_path, bpm_override=bpm_override)


def build_from_notes(note_text: str, bpm: float = 120.0,
                     instrument: str = 'piano') -> dict[str, Track]:
    """Build a single track from a space-separated note sequence."""
    from core.note_formats import parse_note_sequence, Track

    notes = parse_note_sequence(note_text)
    track = Track(
        track_id=f'{instrument}_1',
        instrument_type=instrument,
        notes=notes,
        bpm=bpm,
    )
    return {track.track_id: track}


def auto_build(data: str, bpm: float = 120.0, instrument: str = 'piano',
               **kwargs) -> dict[str, Track]:
    """Auto-detect input type and build tracks accordingly.

    Args:
        data:       Tab text, chord sequence, MIDI path, or note sequence.
        bpm:        Tempo in BPM.
        instrument: Target instrument (used for tab/notes/chords).
        **kwargs:   Passed to the underlying builder.

    Returns:
        dict[str, Track]
    """
    kind = detect_input_type(data)
    if kind == 'midi':
        return build_from_midi(data, bpm_override=bpm if bpm != 120.0 else None)
    elif kind in ('tab', 'tab_simple'):
        return build_from_tab(data, bpm=bpm, instrument=instrument, **kwargs)
    elif kind == 'chord':
        return build_from_chords(data, bpm=bpm, instrument=instrument, **kwargs)
    else:
        return build_from_notes(data, bpm=bpm, instrument=instrument)
