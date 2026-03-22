"""
synthesis/tab_parser.py
Parse guitar tablature text format into NoteEvents.

Standard tab format:
    e|--0--2--3--|
    B|--1--3-----|
    G|--0--2-----|
    D|--2--0-----|
    A|--3--------|
    E|--0--------|

Each column (time slice) maps fret numbers on each string to MIDI notes.
"""

from __future__ import annotations
import re
from core.note_formats import NoteEvent, Track, midi_to_hz


# Standard tuning MIDI for guitar strings (low E to high E)
# Index 0 = low E (E2), index 5 = high e (E4)
GUITAR_STRING_TUNING = [40, 45, 50, 55, 59, 64]  # E2 A2 D3 G3 B3 E4

# Standard 4-string bass tuning
BASS_STRING_TUNING = [28, 33, 38, 43]  # E1 A1 D2 G2

# String name to index (guitar: high to low in standard notation)
GUITAR_STRING_ORDER = ['e', 'B', 'G', 'D', 'A', 'E']  # high to low
GUITAR_STRING_MIDI  = [64, 59, 55, 50, 45, 40]         # matching MIDI


def parse_tab(tab_text: str, bpm: float = 120.0,
              beat_per_column: float = 0.5,
              instrument: str = 'guitar') -> Track:
    """Parse a 6-line (guitar) or 4-line (bass) tab into a Track.

    Args:
        tab_text:         Raw tab string with string lines and fret numbers.
        bpm:              Tempo for the resulting track.
        beat_per_column:  How many beats each column represents (default 0.5 = 8th note).
        instrument:       'guitar' or 'bass'

    Returns:
        Track with instrument_type set and notes filled in.

    Example tab input:
        e|--0--2--3--|
        B|--0--3-----|
        G|--1--2-----|
        D|--2--0-----|
        A|--3--------|
        E|--0--------|
    """
    string_tuning = GUITAR_STRING_MIDI if instrument == 'guitar' else [43, 38, 33, 28]
    string_names  = GUITAR_STRING_ORDER if instrument == 'guitar' else ['G', 'D', 'A', 'E']
    n_strings = len(string_names)

    # Extract lines
    lines_raw = [l.strip() for l in tab_text.strip().splitlines() if l.strip()]
    # Filter to lines that look like tab lines (contain | or digits)
    tab_lines = [l for l in lines_raw if '|' in l or re.search(r'\d', l)]
    if len(tab_lines) < n_strings:
        raise ValueError(
            f'Expected {n_strings} string lines, found {len(tab_lines)}.\n'
            'Format: e|--0--2--| on separate lines, high string first.'
        )
    tab_lines = tab_lines[:n_strings]

    # Remove string name prefix: "e|" or "E|" etc.
    body_lines = []
    for line in tab_lines:
        if '|' in line:
            # Take everything after the first '|', before the last '|'
            parts = line.split('|')
            body = parts[1] if len(parts) >= 2 else line
        else:
            body = line
        body_lines.append(body)

    # Normalize length (pad shorter lines with dashes)
    max_len = max(len(b) for b in body_lines)
    body_lines = [b.ljust(max_len, '-') for b in body_lines]

    # Parse column by column (each '-' or digit)
    notes: list[NoteEvent] = []
    col = 0
    beat = 0.0
    while col < max_len:
        # Scan each string at this column
        hits = []  # (string_index, fret) pairs
        # Handle multi-digit fret numbers (e.g. "12", "10")
        max_fret_len = 1
        for s in range(n_strings):
            if col < len(body_lines[s]) and body_lines[s][col].isdigit():
                # Count consecutive digits
                j = col
                while j < len(body_lines[s]) and body_lines[s][j].isdigit():
                    j += 1
                max_fret_len = max(max_fret_len, j - col)

        for s in range(n_strings):
            chunk = body_lines[s][col:col + max_fret_len] if col < len(body_lines[s]) else '-' * max_fret_len
            chunk = chunk.rstrip('-').rstrip()
            if chunk and chunk.isdigit():
                fret = int(chunk)
                # Guitar strings are listed high->low in tab, so index 0=high e
                # string_tuning is also high-to-low
                midi = string_tuning[s] + fret
                hits.append(midi)

        if hits:
            # Average all simultaneous hits (for simplicity; real chords could be separate tracks)
            # Or emit each as a separate event at the same start_beat
            for midi in hits:
                ne = NoteEvent(
                    pitch_hz=midi_to_hz(midi),
                    duration_beats=beat_per_column,
                    velocity=0.8,
                    start_beat=beat,
                )
                notes.append(ne)

        col += max_fret_len
        beat += beat_per_column

    # Sort by start_beat for clean iteration
    notes.sort(key=lambda n: n.start_beat)

    return Track(
        track_id=f'{instrument}_tab',
        instrument_type=instrument,
        notes=notes,
        bpm=bpm,
    )


def tab_from_string(notes_and_frets: str, instrument: str = 'guitar',
                    bpm: float = 120.0) -> Track:
    """Parse a simplified single-line tab like '0-2-3-5-7' or 'e|0-2-3-5-7|'.

    Useful for quick melody input.
    """
    tuning = GUITAR_STRING_MIDI[0]  # high e by default
    raw = notes_and_frets.strip()
    # Strip string name prefix like "e|" or "E|"
    if '|' in raw:
        raw = raw.split('|', 1)[1].rstrip('|')
    parts = re.split(r'[-,\s]+', raw.strip())
    events = []
    beat = 0.0
    for p in parts:
        if p == '' or p == 'x' or p == 'X':
            beat += 0.5
            continue
        if p.isdigit():
            fret = int(p)
            midi = tuning + fret
            events.append(NoteEvent(
                pitch_hz=midi_to_hz(midi),
                duration_beats=0.5,
                velocity=0.8,
                start_beat=beat,
            ))
        beat += 0.5

    return Track(
        track_id=f'{instrument}_tab',
        instrument_type=instrument,
        notes=events,
        bpm=bpm,
    )
