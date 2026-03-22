"""
synthesis/midi_parser.py
Parse MIDI files into Tracks using music21.

General MIDI program number -> instrument_type mapping:
  0-7:   piano
  8-15:  keyboard (piano fallback)
  24-31: guitar
  32-39: bass
  40-47: violin/strings
  48-55: strings (violin fallback)
  56-63: trumpet
  64-71: saxophone
  72-79: flute
  channel 9 (0-indexed): drums
"""

from __future__ import annotations
from core.note_formats import NoteEvent, Track, midi_to_hz

# GM program number -> instrument_type
def _program_to_instrument(program: int, is_drum_channel: bool = False) -> str:
    if is_drum_channel:
        return 'drums'
    if 0 <= program <= 23:
        return 'piano'    # piano + organ/keyboard → piano
    if 24 <= program <= 31:
        return 'guitar'
    if 32 <= program <= 39:
        return 'bass'
    if 40 <= program <= 47:
        return 'violin'
    if 48 <= program <= 55:
        return 'cello'
    if 56 <= program <= 63:
        return 'trumpet'
    if 64 <= program <= 71:
        return 'saxophone'
    if 72 <= program <= 79:
        return 'flute'
    if 80 <= program <= 87:
        return 'violin'   # synth lead → violin approximation
    if 88 <= program <= 95:
        return 'flute'    # synth pad → flute
    if 104 <= program <= 111:
        return 'guitar'   # ethnic/banjo → guitar
    return 'piano'        # catch-all


def parse_midi_file(path: str, bpm_override: float | None = None) -> dict[str, Track]:
    """Parse a MIDI file and return a dict of track_id -> Track.

    Uses music21 to read the MIDI. Maps GM program numbers to instrument types.

    Args:
        path:         Path to the .mid file.
        bpm_override: If provided, override all track BPMs with this value.

    Returns:
        dict[str, Track] — one Track per MIDI track/instrument found.
    """
    try:
        import music21
        from music21 import converter, tempo
    except ImportError:
        raise ImportError('music21 is required for MIDI parsing. pip install music21')

    score = converter.parse(path)
    result: dict[str, Track] = {}

    # Extract BPM — use recurse() (flatten() is deprecated for score-level search)
    default_bpm = 120.0
    try:
        for el in score.recurse().getElementsByClass(tempo.MetronomeMark):
            if el.number:
                default_bpm = float(el.number)
                break
    except Exception:
        pass
    if bpm_override:
        default_bpm = bpm_override

    track_counts: dict[str, int] = {}
    parts = list(score.parts) or [score]   # fallback: treat whole score as one part

    for part in parts:
        # Detect instrument
        instr_obj = None
        try:
            instr_list = part.getInstruments(returnDefault=True)
            instr_obj  = instr_list.first() if instr_list else None
        except Exception:
            pass

        program   = 0
        is_drum   = False
        label_raw = ''
        if instr_obj:
            if getattr(instr_obj, 'midiProgram', None) is not None:
                program = int(instr_obj.midiProgram)
            if getattr(instr_obj, 'midiChannel', None) in (9, 10):
                is_drum = True
            label_raw = getattr(instr_obj, 'instrumentName', '') or ''

        instr_type = _program_to_instrument(program, is_drum)
        track_counts[instr_type] = track_counts.get(instr_type, 0) + 1
        track_id = f'{instr_type}_{track_counts[instr_type]}'

        # Flatten the part — use flatten() which avoids deprecation in music21 ≥ 8
        notes: list[NoteEvent] = []
        try:
            try:
                elements = part.flatten().notesAndRests
            except AttributeError:
                elements = part.flat.notesAndRests   # music21 < 8 fallback
        except Exception:
            continue

        for element in elements:
            try:
                if element.isRest:
                    # Rests are skipped — each note has an explicit start_beat so
                    # silence is implicit; adding rest events would re-render as noise.
                    continue

                offset_beats = float(element.offset)
                dur_beats    = float(element.duration.quarterLength)
                if dur_beats <= 0:
                    continue

                # Velocity: None → 0.7 default; guard against 0 (note-off artefacts)
                raw_vel = None
                try:
                    raw_vel = element.volume.velocity
                except Exception:
                    pass
                vel = (int(raw_vel) / 127.0) if raw_vel is not None else 0.7
                vel = max(0.05, min(1.0, vel))

                if hasattr(element, 'pitch'):
                    # Single note
                    notes.append(NoteEvent(
                        pitch_hz       = midi_to_hz(int(element.pitch.midi)),
                        duration_beats = dur_beats,
                        velocity       = vel,
                        start_beat     = offset_beats,
                        raw_input      = str(element.pitch),
                    ))
                elif hasattr(element, 'pitches'):
                    # Chord — one NoteEvent per pitch
                    for p in element.pitches:
                        notes.append(NoteEvent(
                            pitch_hz       = midi_to_hz(int(p.midi)),
                            duration_beats = dur_beats,
                            velocity       = vel,
                            start_beat     = offset_beats,
                            raw_input      = str(p),
                        ))
            except Exception:
                continue

        if notes:
            notes.sort(key=lambda n: n.start_beat)
            result[track_id] = Track(
                track_id        = track_id,
                instrument_type = instr_type,
                notes           = notes,
                bpm             = default_bpm,
                label           = label_raw or f'{instr_type.capitalize()} {track_counts[instr_type]}',
            )

    return result


def midi_info(path: str) -> dict:
    """Return metadata about a MIDI file."""
    try:
        from music21 import converter
        score = converter.parse(path)
        return {
            'parts': len(score.parts),
            'duration_beats': float(score.duration.quarterLength),
            'part_names': [
                str(p.partName or f'Part {i+1}')
                for i, p in enumerate(score.parts)
            ],
        }
    except Exception as e:
        return {'error': str(e)}
