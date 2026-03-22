"""
instruments/drums/patterns.py
Drum patterns as hit schedules.

Each pattern is dict[drum_type, list[beat_position]]
Beat positions are in quarter-note beats (0.0, 0.5, 1.0, etc.)
"""

from core.note_formats import NoteEvent, midi_to_hz

# General MIDI drum note numbers (we use these as pitch encoding)
KICK    = 36   # C2
SNARE   = 38   # D2
HIHAT   = 42   # F#2
OPENHAT = 46   # Bb2
RIM     = 37   # C#2
CRASH   = 49   # C#3
TOM_HI  = 50   # D3
TOM_MID = 47   # B2
TOM_LOW = 45   # A2

DRUM_NAMES = {
    KICK: 'kick', SNARE: 'snare', HIHAT: 'hihat',
    OPENHAT: 'openhat', RIM: 'rim', CRASH: 'crash',
    TOM_HI: 'tom_hi', TOM_MID: 'tom_mid', TOM_LOW: 'tom_low',
}


def _build(hit_schedule: dict[int, list[float]], bars: int = 1,
           beats_per_bar: int = 4) -> list[tuple]:
    """Convert hit schedule to (note_str, duration) tuples for build_sequential_track."""
    events = []
    total_beats = bars * beats_per_bar
    for midi_note, positions in hit_schedule.items():
        for pos in positions:
            if 0 <= pos < total_beats:
                events.append((_drum_note_str(midi_note), pos))
    # Sort by beat position; return as flat NoteEvent-compatible list
    events.sort(key=lambda x: x[1])
    return events


def _drum_note_str(midi_note: int) -> str:
    """Encode drum type as a MIDI-number string (our drums.py decodes this)."""
    return str(midi_note)


# ---------------------------------------------------------------------------
# Pattern definitions (1 bar each, intended to loop)
# ---------------------------------------------------------------------------

# Rock 4/4 — kick 1&3, snare 2&4, hihat every 8th
_ROCK = {
    KICK:  [0.0, 2.0, 2.5, 3.5],
    SNARE: [1.0, 3.0],
    HIHAT: [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5],
}

# Jazz swing — ride pattern, kick on 1, snare 2&4 (lighter)
_JAZZ = {
    KICK:    [0.0, 2.0],
    SNARE:   [1.0, 3.0],
    OPENHAT: [0.0, 0.67, 1.0, 1.67, 2.0, 2.67, 3.0, 3.67],
}

# Waltz 3/4 — kick on 1, snare on 2 and 3
_WALTZ = {
    KICK:  [0.0],
    SNARE: [1.0, 2.0],
    HIHAT: [0.0, 1.0, 2.0],
}

# March 4/4 — military feel
_MARCH = {
    KICK:  [0.0, 2.0],
    SNARE: [1.0, 3.0, 3.5],
    HIHAT: [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5],
}

# Bossa Nova — syncopated
_BOSSA_NOVA = {
    KICK:  [0.0, 1.5, 3.0],
    RIM:   [0.5, 1.5, 2.5, 3.5],
    HIHAT: [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5],
}

# Reggae one-drop — kick on 3, snare on 3, hihat steady
_REGGAE = {
    KICK:  [2.0],
    SNARE: [2.0],
    HIHAT: [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5],
    OPENHAT: [1.5, 3.5],
}

# 8th-note funk
_FUNK = {
    KICK:  [0.0, 0.75, 2.0, 2.5, 3.25],
    SNARE: [1.0, 3.0],
    HIHAT: [0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75,
            2.0, 2.25, 2.5, 2.75, 3.0, 3.25, 3.5, 3.75],
}

# Single stroke roll (exercise)
_SINGLE_STROKE = {
    SNARE: [i * 0.25 for i in range(16)],
}

# Paradiddle (exercise)
_PARADIDDLE = {
    SNARE: [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5],
    TOM_HI: [0.25, 0.75, 1.25, 1.75, 2.25, 2.75, 3.25, 3.75],
}


def build_drum_pattern(pattern_name: str, bars: int = 2) -> list[tuple]:
    """Return raw (midi_str, beat_pos) list for a given pattern, repeated over `bars` bars."""
    patterns = {
        'rock':          _ROCK,
        'jazz':          _JAZZ,
        'waltz':         _WALTZ,
        'march':         _MARCH,
        'bossa_nova':    _BOSSA_NOVA,
        'reggae':        _REGGAE,
        'funk':          _FUNK,
        'single_stroke': _SINGLE_STROKE,
        'paradiddle':    _PARADIDDLE,
    }
    beats_per_bar = 3 if pattern_name == 'waltz' else 4
    sched = patterns.get(pattern_name, _ROCK)

    # Expand across multiple bars
    all_events = []
    for bar in range(bars):
        offset = bar * beats_per_bar
        for midi_note, positions in sched.items():
            for pos in positions:
                beat = pos + offset
                all_events.append((_drum_note_str(midi_note), beat))

    all_events.sort(key=lambda x: x[1])

    # Convert to (note_str, duration, velocity) tuples where duration = time to next hit
    result = []
    for i, (note_str, beat) in enumerate(all_events):
        next_beat = all_events[i + 1][1] if i + 1 < len(all_events) else bars * beats_per_bar
        duration = max(0.125, next_beat - beat)
        result.append((note_str, duration, 0.85))
    return result


# Pre-built pattern lookup for instruments/drums/drums.py
DRUM_PATTERNS = {
    name: build_drum_pattern(name, bars=2)
    for name in ['rock', 'jazz', 'waltz', 'march', 'bossa_nova',
                 'reggae', 'funk', 'single_stroke', 'paradiddle']
}
