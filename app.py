"""
app.py — Flask web frontend for Music Orchestra Studio.

Run: python app.py
Opens: http://localhost:5001
"""

from __future__ import annotations
import os
import sys
import json
import re
import tempfile
import threading
import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

def _auto_install_dependencies():
    import subprocess
    missing = []
    for pkg in ['flask', 'sounddevice', 'numpy', 'scipy', 'transformers', 'torch', 'requests']:
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    if missing:
        print(f'Missing required packages: {", ".join(missing)}')
        print('Installing automatically... Please wait.')
        try:
            subprocess.check_call([sys.executable, '-m', 'pip', 'install', *missing])
            print('Installation complete!')
        except Exception as e:
            print(f'Failed to install automatically: {e}')

_auto_install_dependencies()

from flask import Flask, request, jsonify, send_file, render_template

app = Flask(__name__, template_folder='web/templates', static_folder='web/static')

# Global state
_engine = None
_instruments = None
_lock = threading.Lock()

CLIPS_DIR = os.path.join(ROOT, 'clips')
os.makedirs(CLIPS_DIR, exist_ok=True)


def get_engine():
    global _engine
    if _engine is None:
        from core.orchestra import OrchestraEngine
        _engine = OrchestraEngine()
    return _engine


def get_instruments():
    global _instruments
    if _instruments is None:
        from instruments.piano.piano import Piano
        from instruments.violin.violin import Violin
        from instruments.cello.cello import Cello
        from instruments.flute.flute import Flute
        from instruments.saxophone.saxophone import Saxophone
        from instruments.trumpet.trumpet import Trumpet
        from instruments.guitar.guitar import Guitar
        from instruments.bass.bass import Bass
        from instruments.drums.drums import Drums
        _instruments = {
            'piano':     Piano(),
            'violin':    Violin(),
            'cello':     Cello(),
            'flute':     Flute(),
            'saxophone': Saxophone(),
            'trumpet':   Trumpet(),
            'guitar':    Guitar(),
            'bass':      Bass(),
            'drums':     Drums(),
        }
    return _instruments


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def note_to_dict(note) -> dict:
    return {
        'pitch_hz':       note.pitch_hz,
        'duration_beats': note.duration_beats,
        'velocity':       note.velocity,
        'volume':         getattr(note, 'volume', 1.0),
        'start_beat':     note.start_beat,
        'is_rest':        note.is_rest,
        'raw_input':      note.raw_input,
    }


def dict_to_note(d: dict):
    from core.note_formats import NoteEvent
    return NoteEvent(
        pitch_hz       = float(d.get('pitch_hz', 0.0)),
        duration_beats = float(d.get('duration_beats', 1.0)),
        velocity       = float(d.get('velocity', 1.0)),
        start_beat     = float(d.get('start_beat', 0.0)),
        is_rest        = bool(d.get('is_rest', False)),
        raw_input      = str(d.get('raw_input', '')),
        volume         = float(d.get('volume', 1.0)),
    )


def track_to_dict(tid: str, track) -> dict:
    return {
        'track_id':            tid,
        'instrument_type':     track.instrument_type,
        'label':               track.label or tid,
        'is_active':           track.is_active,
        'volume':              track.volume,
        'pan':                 track.pan,
        'reverb':              track.reverb,
        'bpm':                 track.bpm,
        'transpose_semitones': track.transpose_semitones,
        'total_beats':         track.total_beats(),
        'note_count':          len(track.notes),
        'selected_tune':       getattr(track, 'selected_tune', None),
    }


def _next_track_id(instrument: str, engine) -> str:
    nums = []
    prefix = f'{instrument}_'
    for tid in engine.tracks:
        if tid.startswith(prefix):
            suffix = tid[len(prefix):]
            if suffix.isdigit():
                nums.append(int(suffix))
    return f'{instrument}_{max(nums) + 1 if nums else 1}'


def _clip_path(name: str) -> str:
    safe = re.sub(r'[^\w\-]', '_', name)
    return os.path.join(CLIPS_DIR, f'{safe}.json')


# ---------------------------------------------------------------------------
# Routes — original
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/instruments', methods=['GET'])
def api_instruments():
    """Return all instruments and their available tunes."""
    instruments = get_instruments()
    result = {}
    for name, inst in instruments.items():
        result[name] = {
            'name': name,
            'tunes': inst.get_tune_names(),
            'natural_volume': inst.natural_volume,
        }
    return jsonify(result)


@app.route('/api/tracks', methods=['GET'])
def api_tracks():
    """Return all current tracks with their settings."""
    engine = get_engine()
    result = {tid: track_to_dict(tid, t) for tid, t in engine.tracks.items()}
    return jsonify(result)


@app.route('/api/play', methods=['POST'])
def api_play():
    """Play a preset tune on one instrument.

    Body: { "instrument": "piano", "tune": "fur_elise", "bpm": 138 }
    Returns: { "audio_url": "/audio/piano_1.wav" }
    """
    data = request.get_json() or {}
    instrument = data.get('instrument', 'piano')
    tune = data.get('tune')
    bpm  = float(data.get('bpm', 120.0))

    instruments = get_instruments()
    engine = get_engine()

    inst = instruments.get(instrument)
    if inst is None:
        return jsonify({'error': f'Unknown instrument: {instrument}'}), 400

    if tune is None:
        tune = inst.get_tune_names()[0]
    if tune not in inst.get_all_tunes():
        return jsonify({'error': f'Unknown tune: {tune}'}), 400

    track_id = f'{instrument}_1'
    with _lock:
        track = inst.build_track(tune, bpm=bpm, track_id=track_id)
        track.is_active = True
        track.selected_tune = tune
        engine.tracks[track_id] = track
        wav_path = os.path.join(tempfile.gettempdir(), f'{track_id}.wav')
        engine.export_track_wav(track_id, inst, path=wav_path)

    return jsonify({'audio_url': f'/audio/{os.path.basename(wav_path)}',
                    'track_id': track_id, 'tune': tune})


@app.route('/api/orchestra', methods=['POST'])
def api_orchestra():
    """Render all active tracks as orchestra.

    Body: { "bpm": 120 }  (optional)
    Returns: { "audio_url": "/audio/orchestra.wav" }
    """
    data = request.get_json() or {}
    bpm = float(data.get('bpm', 120.0))

    instruments = get_instruments()
    engine = get_engine()

    with _lock:
        for track in engine.tracks.values():
            track.bpm = bpm

        wav_path = os.path.join(tempfile.gettempdir(), 'orchestra.wav')
        engine.export_orchestra_wav(instruments, path=wav_path)

    return jsonify({'audio_url': '/audio/orchestra.wav'})


@app.route('/api/synth', methods=['POST'])
def api_synth():
    """Synthesize from tab, chords, notes, or MIDI."""
    data = request.get_json() or {}
    synth_type = data.get('type', 'chord')
    synth_data = data.get('data', '')
    bpm  = float(data.get('bpm', 120.0))
    instrument = data.get('instrument', 'piano')

    instruments = get_instruments()
    engine = get_engine()

    from synthesis.song_builder import (build_from_chords, build_from_tab,
                                         build_from_notes)
    try:
        if synth_type == 'chord':
            tracks = build_from_chords(synth_data, bpm=bpm, instrument=instrument)
        elif synth_type == 'tab':
            tracks = build_from_tab(synth_data, bpm=bpm, instrument='guitar')
        elif synth_type == 'notes':
            tracks = build_from_notes(synth_data, bpm=bpm, instrument=instrument)
        else:
            return jsonify({'error': f'Unknown synth type: {synth_type}'}), 400
    except Exception as e:
        return jsonify({'error': str(e)}), 400

    with _lock:
        for track in tracks.values():
            engine.tracks[track.track_id] = track

        # Render only the newly synthesized tracks — avoid mixing in stale
        # tracks from previous /api/play calls.
        synth_ids = set(tracks.keys())
        prev_active = {tid: t.is_active for tid, t in engine.tracks.items()}
        for tid, t in engine.tracks.items():
            t.is_active = tid in synth_ids

        wav_path = os.path.join(tempfile.gettempdir(), 'synth.wav')
        engine.export_orchestra_wav(instruments, path=wav_path)

        # Restore active states; synth tracks remain active
        for tid, t in engine.tracks.items():
            t.is_active = prev_active.get(tid, True)
        for tid in synth_ids:
            if tid in engine.tracks:
                engine.tracks[tid].is_active = True

    return jsonify({
        'audio_url': '/audio/synth.wav',
        'tracks': list(tracks.keys()),
    })


@app.route('/api/settings', methods=['POST'])
def api_settings():
    """Update track settings.

    Body: { "track_id": "piano_1", "volume": 80, "bpm": 120, "pan": -20,
            "reverb": 15, "transpose": 0, "is_active": true, "label": "..." }
    """
    data = request.get_json() or {}
    track_id = data.get('track_id')
    engine = get_engine()

    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    if 'volume' in data:
        engine.set_volume(track_id, float(data['volume']) / 100.0)
    if 'pan' in data:
        engine.set_pan(track_id, float(data['pan']) / 100.0)
    if 'reverb' in data:
        engine.set_reverb(track_id, float(data['reverb']) / 100.0)
    if 'bpm' in data:
        engine.set_bpm(track_id, float(data['bpm']))
    if 'transpose' in data:
        engine.set_transpose(track_id, int(data['transpose']))
    if 'is_active' in data:
        engine.set_active(track_id, bool(data['is_active']))
    if 'label' in data:
        engine.tracks[track_id].label = str(data['label'])

    return jsonify({'ok': True, 'track_id': track_id})


@app.route('/api/toggle', methods=['POST'])
def api_toggle():
    """Toggle a track on/off. Body: { "track_id": "violin_1" }"""
    data = request.get_json() or {}
    track_id = data.get('track_id')
    engine = get_engine()
    track = engine.tracks.get(track_id)
    if track is None:
        return jsonify({'error': f'Track {track_id} not found'}), 404
    track.is_active = not track.is_active
    return jsonify({'track_id': track_id, 'is_active': track.is_active})


@app.route('/api/chord_info', methods=['GET'])
def api_chord_info():
    """Get info about a chord symbol. ?symbol=Am"""
    symbol = request.args.get('symbol', 'C')
    try:
        from synthesis.chord_parser import chord_info
        return jsonify(chord_info(symbol))
    except ValueError as e:
        return jsonify({'error': str(e)}), 400


@app.route('/audio/<filename>')
def serve_audio(filename: str):
    """Serve a rendered WAV file."""
    path = os.path.join(tempfile.gettempdir(), filename)
    if not os.path.isfile(path):
        return jsonify({'error': 'File not found'}), 404
    return send_file(path, mimetype='audio/wav')


# ---------------------------------------------------------------------------
# Routes — Track management
# ---------------------------------------------------------------------------

@app.route('/api/tracks/add', methods=['POST'])
def api_add_track():
    """Add a new track instance.

    Body: { instrument, label, bpm, volume, tune }
    Returns: track info dict
    """
    data = request.get_json() or {}
    instrument = data.get('instrument', 'piano')
    label      = data.get('label', '')
    bpm        = float(data.get('bpm', 120.0))
    volume     = float(data.get('volume', 80.0)) / 100.0
    tune       = data.get('tune')

    instruments = get_instruments()
    engine = get_engine()

    if instrument not in instruments:
        return jsonify({'error': f'Unknown instrument: {instrument}'}), 400

    inst = instruments[instrument]
    track_id = _next_track_id(instrument, engine)

    with _lock:
        loaded_tune = None
        if tune and tune in inst.get_all_tunes():
            track = inst.build_track(tune, bpm=bpm, track_id=track_id)
            loaded_tune = tune
        else:
            first_tune = inst.get_tune_names()[0] if inst.get_tune_names() else None
            if first_tune:
                track = inst.build_track(first_tune, bpm=bpm, track_id=track_id)
                loaded_tune = first_tune
            else:
                from core.note_formats import Track as _Track
                track = _Track(
                    track_id=track_id, instrument_type=instrument,
                    notes=[], bpm=bpm,
                )
        track.volume        = volume
        track.label         = label or f'{instrument.capitalize()} {track_id.split("_")[-1]}'
        track.is_active     = True
        track.selected_tune = loaded_tune
        engine.tracks[track_id] = track

    return jsonify(track_to_dict(track_id, track))


@app.route('/api/tracks/<track_id>', methods=['DELETE'])
def api_delete_track(track_id):
    """Remove a track."""
    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404
    with _lock:
        del engine.tracks[track_id]
    return jsonify({'ok': True, 'track_id': track_id})


# ---------------------------------------------------------------------------
# Routes — Note CRUD
# ---------------------------------------------------------------------------

@app.route('/api/track/<track_id>/notes', methods=['GET'])
def api_get_notes(track_id):
    """Get all notes for a track."""
    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404
    track = engine.tracks[track_id]
    return jsonify({
        'track_id': track_id,
        'bpm':      track.bpm,
        'notes':    [note_to_dict(n) for n in track.notes],
    })


@app.route('/api/track/<track_id>/notes', methods=['PUT'])
def api_set_notes(track_id):
    """Replace all notes for a track.

    Body: { notes: [{pitch_hz, duration_beats, velocity, start_beat, is_rest}, ...] }
    """
    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    data = request.get_json() or {}
    note_dicts = data.get('notes', [])
    try:
        notes = [dict_to_note(d) for d in note_dicts]
    except Exception as e:
        return jsonify({'error': f'Invalid note data: {e}'}), 400

    with _lock:
        engine.tracks[track_id].notes = notes

    return jsonify({'ok': True, 'track_id': track_id, 'note_count': len(notes)})


@app.route('/api/track/<track_id>/load_tune', methods=['POST'])
def api_load_tune(track_id):
    """Replace a track's notes with a preset tune (keeps all other settings).

    Body: { tune, bpm }
    """
    engine      = get_engine()
    instruments = get_instruments()

    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    data = request.get_json() or {}
    tune = data.get('tune')
    bpm  = float(data.get('bpm', engine.tracks[track_id].bpm))

    track = engine.tracks[track_id]
    inst  = instruments.get(track.instrument_type)
    if inst is None:
        return jsonify({'error': f'Unknown instrument: {track.instrument_type}'}), 400

    all_tunes = inst.get_all_tunes()
    if tune not in all_tunes:
        return jsonify({'error': f'Unknown tune: {tune}'}), 400

    tmp = inst.build_track(tune, bpm=bpm, track_id=track_id)

    with _lock:
        engine.tracks[track_id].notes         = tmp.notes
        engine.tracks[track_id].bpm           = bpm
        engine.tracks[track_id].selected_tune = tune

    return jsonify({'ok': True, 'note_count': len(tmp.notes)})


@app.route('/api/arrangement', methods=['GET'])
def api_arrangement():
    """Return per-beat note density for every track (used by the timeline view)."""
    engine = get_engine()
    result = {}
    for tid, t in engine.tracks.items():
        total  = t.total_beats()
        offset = getattr(t, '_offset_beats', 0.0)
        bins   = max(1, int(total) + 1) if total > 0 else 1
        density = [0] * bins
        for n in t.notes:
            if not n.is_rest and n.pitch_hz > 0:
                b = int(n.start_beat)
                if 0 <= b < bins:
                    density[b] += 1
        result[tid] = {
            'track_id':        tid,
            'instrument_type': t.instrument_type,
            'label':           t.label or tid,
            'is_active':       t.is_active,
            'total_beats':     total,
            'bpm':             t.bpm,
            'note_count':      len(t.notes),
            'density':         density,
            'offset_beats':    offset,
        }
    return jsonify(result)


@app.route('/api/track/<track_id>/loop', methods=['POST'])
def api_loop_track(track_id):
    """Repeat (loop) the track's notes to fill a given number of bars.

    Body: { "bars": int }  — target length in bars (4 beats each).
    """
    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    data  = request.get_json() or {}
    bars  = max(1, int(data.get('bars', 8)))
    track = engine.tracks[track_id]

    if not track.notes:
        return jsonify({'error': 'Track has no notes to loop'}), 400

    from core.note_formats import NoteEvent
    import math

    actual_beats  = track.total_beats()
    # Snap the pattern length to the nearest full bar (1 bar = 4 beats) 
    # so looping doesn't drift if the track ends with a rest!
    pattern_end   = max(4.0, math.ceil(actual_beats / 4.0) * 4.0)
    target_beats  = bars * 4.0

    if actual_beats <= 0:
        return jsonify({'error': 'Track has zero-length notes'}), 400

    looped = []
    offset = 0.0
    while offset < target_beats:
        for n in track.notes:
            new_start = n.start_beat + offset
            if new_start >= target_beats:
                break
            looped.append(NoteEvent(
                pitch_hz       = n.pitch_hz,
                duration_beats = n.duration_beats,
                velocity       = n.velocity,
                start_beat     = new_start,
                is_rest        = n.is_rest,
                raw_input      = n.raw_input,
                volume         = getattr(n, 'volume', 1.0),
            ))
        offset += pattern_end

    track.notes = looped
    return jsonify({
        'ok':         True,
        'track_id':   track_id,
        'note_count': len(looped),
        'total_beats': track.total_beats(),
    })


@app.route('/api/track/<track_id>/shift', methods=['POST'])
def api_shift_track(track_id):
    """Shift all notes in a track by setting a new start offset.

    Body: { "offset_beats": float }  — absolute position where the clip starts.
    All note start_beat values are adjusted so the earliest note lands at offset_beats.
    """
    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    data   = request.get_json() or {}
    offset = float(data.get('offset_beats', 0.0))
    offset = max(0.0, offset)

    track = engine.tracks[track_id]
    if not track.notes:
        return jsonify({'ok': True, 'offset_beats': offset})

    # Find current earliest note start
    min_start = min(n.start_beat for n in track.notes)
    delta     = offset - min_start

    if abs(delta) > 0.001:
        for n in track.notes:
            n.start_beat = max(0.0, n.start_beat + delta)

    # Remember visual offset for the arrangement view
    track._offset_beats = offset

    return jsonify({'ok': True, 'offset_beats': offset, 'track_id': track_id})


@app.route('/api/track/<track_id>/duplicate', methods=['POST'])
def api_duplicate_track(track_id):
    """Create an exact copy of a track with a new track_id."""
    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    from core.note_formats import Track as _Track, NoteEvent

    src    = engine.tracks[track_id]
    new_id = _next_track_id(src.instrument_type, engine)

    with _lock:
        dup = _Track(
            track_id           = new_id,
            instrument_type    = src.instrument_type,
            notes              = [NoteEvent(
                pitch_hz       = n.pitch_hz,
                duration_beats = n.duration_beats,
                velocity       = n.velocity,
                start_beat     = n.start_beat,
                is_rest        = n.is_rest,
                raw_input      = n.raw_input,
                volume         = getattr(n, 'volume', 1.0),
            ) for n in src.notes],
            bpm                = src.bpm,
            volume             = src.volume,
            pan                = src.pan,
            reverb             = src.reverb,
            transpose_semitones= src.transpose_semitones,
            is_active          = src.is_active,
            label              = (src.label or src.instrument_type.capitalize()) + ' (copy)',
        )
        dup._offset_beats  = getattr(src, '_offset_beats',  0.0)
        dup.selected_tune  = getattr(src, 'selected_tune',  None)
        engine.tracks[new_id] = dup

    return jsonify(track_to_dict(new_id, dup))


@app.route('/api/track/<track_id>/clear', methods=['POST'])
def api_clear_track(track_id):
    """Remove all notes from a track (keeps track settings)."""
    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    with _lock:
        engine.tracks[track_id].notes = []
        engine.tracks[track_id]._offset_beats = 0.0

    return jsonify({'ok': True, 'track_id': track_id})


@app.route('/api/track/<track_id>/render', methods=['POST'])
def api_render_track(track_id):
    """Render a single track to a WAV file."""
    engine = get_engine()
    instruments = get_instruments()

    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    track = engine.tracks[track_id]
    inst  = instruments.get(track.instrument_type) or instruments.get('piano')
    if inst is None:
        return jsonify({'error': 'No instruments loaded'}), 500

    with _lock:
        wav_path = os.path.join(tempfile.gettempdir(), f'{track_id}.wav')
        engine.export_track_wav(track_id, inst, path=wav_path)

    return jsonify({'audio_url': f'/audio/{os.path.basename(wav_path)}'})


# ---------------------------------------------------------------------------
# Routes — Clip management
# ---------------------------------------------------------------------------

@app.route('/api/clips', methods=['GET'])
def api_clips_list():
    """List all saved clips."""
    clips = []
    for fname in sorted(os.listdir(CLIPS_DIR)):
        if fname.endswith('.json'):
            path = os.path.join(CLIPS_DIR, fname)
            try:
                with open(path) as f:
                    meta = json.load(f)
                clips.append({
                    'name':        meta.get('name', fname[:-5]),
                    'created_at':  meta.get('created_at', ''),
                    'track_count': len(meta.get('tracks', {})),
                })
            except Exception:
                clips.append({'name': fname[:-5], 'created_at': '', 'track_count': 0})
    return jsonify({'clips': clips})


@app.route('/api/clips', methods=['POST'])
def api_clips_save():
    """Save current engine state as a named clip.

    Body: { name: 'my_clip' }
    """
    data = request.get_json() or {}
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'error': 'Clip name is required'}), 400

    engine = get_engine()
    clip = {
        'name':       name,
        'created_at': datetime.datetime.now().isoformat(),
        'tracks': {
            tid: {
                'track_id':            tid,
                'instrument_type':     t.instrument_type,
                'label':               t.label or tid,
                'bpm':                 t.bpm,
                'volume':              t.volume,
                'pan':                 t.pan,
                'reverb':              t.reverb,
                'transpose_semitones': t.transpose_semitones,
                'is_active':           t.is_active,
                'notes':               [note_to_dict(n) for n in t.notes],
            }
            for tid, t in engine.tracks.items()
        },
    }
    path = _clip_path(name)
    with open(path, 'w') as f:
        json.dump(clip, f, indent=2)

    return jsonify({'ok': True, 'name': name})


@app.route('/api/clips/<name>/load', methods=['POST'])
def api_clips_load(name):
    """Load a saved clip into the engine (replaces current tracks)."""
    path = _clip_path(name)
    if not os.path.isfile(path):
        return jsonify({'error': f'Clip {name!r} not found'}), 404

    with open(path) as f:
        clip = json.load(f)

    from core.note_formats import Track as _Track
    engine = get_engine()
    with _lock:
        engine.tracks.clear()
        for tid, td in clip.get('tracks', {}).items():
            notes = [dict_to_note(n) for n in td.get('notes', [])]
            track = _Track(
                track_id            = tid,
                instrument_type     = td.get('instrument_type', 'piano'),
                notes               = notes,
                bpm                 = float(td.get('bpm', 120.0)),
                volume              = float(td.get('volume', 0.8)),
                pan                 = float(td.get('pan', 0.0)),
                reverb              = float(td.get('reverb', 0.15)),
                transpose_semitones = int(td.get('transpose_semitones', 0)),
                is_active           = bool(td.get('is_active', True)),
                label               = td.get('label', tid),
            )
            engine.tracks[tid] = track

    return jsonify({
        'ok':     True,
        'name':   name,
        'tracks': {tid: track_to_dict(tid, t) for tid, t in engine.tracks.items()},
    })


@app.route('/api/clips/<name>', methods=['DELETE'])
def api_clips_delete(name):
    """Delete a saved clip."""
    path = _clip_path(name)
    if not os.path.isfile(path):
        return jsonify({'error': f'Clip {name!r} not found'}), 404
    os.remove(path)
    return jsonify({'ok': True, 'name': name})


@app.route('/api/clips/<name>/export', methods=['POST'])
def api_clips_export(name):
    """Render a saved clip to WAV without loading it into the engine."""
    path = _clip_path(name)
    if not os.path.isfile(path):
        return jsonify({'error': f'Clip {name!r} not found'}), 404

    with open(path) as f:
        clip = json.load(f)

    from core.note_formats import Track as _Track
    engine    = get_engine()
    instruments = get_instruments()

    with _lock:
        saved = dict(engine.tracks)
        engine.tracks.clear()
        for tid, td in clip.get('tracks', {}).items():
            notes = [dict_to_note(n) for n in td.get('notes', [])]
            track = _Track(
                track_id        = tid,
                instrument_type = td.get('instrument_type', 'piano'),
                notes           = notes,
                bpm             = float(td.get('bpm', 120.0)),
                volume          = float(td.get('volume', 0.8)),
                pan             = float(td.get('pan', 0.0)),
                reverb          = float(td.get('reverb', 0.15)),
                is_active       = bool(td.get('is_active', True)),
                label           = td.get('label', tid),
            )
            engine.tracks[tid] = track

        safe_name = re.sub(r'[^\w\-]', '_', name)
        wav_path  = os.path.join(tempfile.gettempdir(), f'clip_{safe_name}.wav')
        engine.export_orchestra_wav(instruments, path=wav_path)
        engine.tracks = saved

    return jsonify({'audio_url': f'/audio/{os.path.basename(wav_path)}'})


# ---------------------------------------------------------------------------
# Routes — File upload
# ---------------------------------------------------------------------------

ALLOWED_UPLOAD_EXTS = {'.mid', '.midi'}


@app.route('/api/upload', methods=['POST'])
def api_upload():
    """Upload a MIDI file and parse it into tracks.

    Returns: { ok, bpm, tracks: {id: track_info} }
    """
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400

    f = request.files['file']
    if not f.filename:
        return jsonify({'error': 'Empty filename'}), 400

    from werkzeug.utils import secure_filename
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in ALLOWED_UPLOAD_EXTS:
        return jsonify({'error': f'Unsupported type {ext}. Accepted: .mid .midi'}), 400

    upload_dir = os.path.join(tempfile.gettempdir(), 'music_uploads')
    os.makedirs(upload_dir, exist_ok=True)
    save_path = os.path.join(upload_dir, secure_filename(f.filename))
    f.save(save_path)

    try:
        from synthesis.song_builder import build_from_midi
        parsed = build_from_midi(save_path)
    except Exception as e:
        return jsonify({'error': f'Parse error: {e}'}), 400

    engine = get_engine()
    added: dict[str, object] = {}

    with _lock:
        for orig_id, track in parsed.items():
            # Assign a non-colliding track ID
            new_id = _next_track_id(track.instrument_type, engine)
            track.track_id = new_id
            if not track.label or track.label == orig_id:
                track.label = f'{track.instrument_type.capitalize()} (MIDI)'
            engine.tracks[new_id] = track
            added[new_id] = track

    # Extract BPM from first track (all should be the same from one MIDI file)
    bpm = next(iter(added.values())).bpm if added else 120.0

    return jsonify({
        'ok':     True,
        'bpm':    bpm,
        'tracks': {tid: track_to_dict(tid, t) for tid, t in added.items()},
    })


# ---------------------------------------------------------------------------
# Routes — Track editing operations
# ---------------------------------------------------------------------------

@app.route('/api/track/<track_id>/quantize', methods=['POST'])
def api_quantize_track(track_id):
    """Snap notes to a grid.

    Body: { "grid": 0.25|0.5|1.0 }  (beats — 1/16, 1/8, 1/4)
    """
    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    data = request.get_json() or {}
    grid = float(data.get('grid', 0.5))
    if grid <= 0:
        grid = 0.5

    track = engine.tracks[track_id]
    with _lock:
        engine.push_history(track_id)
        for n in track.notes:
            n.start_beat = round(n.start_beat / grid) * grid
            n.duration_beats = max(grid, round(n.duration_beats / grid) * grid)

    return jsonify({'ok': True, 'track_id': track_id, 'note_count': len(track.notes)})


@app.route('/api/track/<track_id>/humanize', methods=['POST'])
def api_humanize_track(track_id):
    """Add subtle random timing/velocity offsets.

    Body: { "amount": 0.0-1.0 }  (0=none, 1=maximum humanization)
    """
    import random

    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    data = request.get_json() or {}
    amount = max(0.0, min(1.0, float(data.get('amount', 0.3))))
    track = engine.tracks[track_id]

    with _lock:
        engine.push_history(track_id)
        for n in track.notes:
            if n.is_rest:
                continue
            # Timing offset: ±0.08 beats at max
            time_jitter = random.gauss(0, 0.08 * amount)
            n.start_beat = max(0.0, n.start_beat + time_jitter)
            # Velocity offset: ±0.12 at max
            vel_jitter = random.gauss(0, 0.12 * amount)
            n.velocity = max(0.05, min(1.0, n.velocity + vel_jitter))

    return jsonify({'ok': True, 'track_id': track_id})


@app.route('/api/track/<track_id>/transpose', methods=['POST'])
def api_transpose_track(track_id):
    """Transpose all notes by N semitones.

    Body: { "semitones": int }
    """
    from core.note_formats import hz_to_midi, midi_to_hz

    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    data = request.get_json() or {}
    semitones = int(data.get('semitones', 0))
    if semitones == 0:
        return jsonify({'ok': True, 'track_id': track_id})

    track = engine.tracks[track_id]
    with _lock:
        engine.push_history(track_id)
        for n in track.notes:
            if n.is_rest or n.pitch_hz <= 0:
                continue
            midi = hz_to_midi(n.pitch_hz)
            new_midi = max(0, min(127, midi + semitones))
            n.pitch_hz = midi_to_hz(new_midi)

    return jsonify({'ok': True, 'track_id': track_id, 'semitones': semitones})


@app.route('/api/track/<track_id>/change_instrument', methods=['POST'])
def api_change_instrument(track_id):
    """Reassign a track's instrument without losing notes.

    Body: { "instrument": "guitar" }
    """
    engine = get_engine()
    instruments = get_instruments()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    data = request.get_json() or {}
    new_inst = data.get('instrument', '')
    if new_inst not in instruments:
        return jsonify({'error': f'Unknown instrument: {new_inst}'}), 400

    with _lock:
        track = engine.tracks[track_id]
        track.instrument_type = new_inst
        if track.label:
            # Update label to reflect new instrument
            track.label = re.sub(
                r'^[A-Z][a-z]+',
                new_inst.capitalize(),
                track.label
            )

    return jsonify({'ok': True, 'track_id': track_id,
                    'instrument_type': new_inst,
                    'label': engine.tracks[track_id].label})


@app.route('/api/track/<track_id>/velocity_scale', methods=['POST'])
def api_velocity_scale(track_id):
    """Scale all note velocities by a factor.

    Body: { "factor": 1.2 }  (>1 = louder, <1 = softer)
    """
    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    data = request.get_json() or {}
    factor = float(data.get('factor', 1.0))

    track = engine.tracks[track_id]
    with _lock:
        engine.push_history(track_id)
        for n in track.notes:
            n.velocity = max(0.05, min(1.0, n.velocity * factor))

    return jsonify({'ok': True, 'track_id': track_id, 'factor': factor})


@app.route('/api/track/<track_id>/time_stretch', methods=['POST'])
def api_time_stretch(track_id):
    """Stretch/compress note timing by a factor.

    Body: { "factor": 2.0 }  (2 = half speed, 0.5 = double speed)
    """
    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    data = request.get_json() or {}
    factor = max(0.1, min(8.0, float(data.get('factor', 1.0))))

    track = engine.tracks[track_id]
    with _lock:
        engine.push_history(track_id)
        if track.notes:
            # Anchor the stretching at the physical start of the clip so it doesn't teleport
            min_start = min(n.start_beat for n in track.notes)
            for n in track.notes:
                # Only stretch internal relative distances
                n.start_beat = min_start + (n.start_beat - min_start) * factor
                n.duration_beats *= factor

    return jsonify({'ok': True, 'track_id': track_id, 'factor': factor,
                    'total_beats': track.total_beats()})


@app.route('/api/track/<track_id>/reverse', methods=['POST'])
def api_reverse_track(track_id):
    """Reverse all notes in a track (retrograde)."""
    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    track = engine.tracks[track_id]
    if not track.notes:
        return jsonify({'ok': True, 'track_id': track_id})

    with _lock:
        engine.push_history(track_id)
        # Preserve the track's global offest timeline position!
        min_start = min(n.start_beat for n in track.notes)
        total = track.total_beats()
        
        for n in track.notes:
            # Reflect the start beat backwards precisely across the active window [min_start, total]
            n.start_beat = max(min_start, total - n.start_beat - n.duration_beats + min_start)
        track.notes.sort(key=lambda n: n.start_beat)

    return jsonify({'ok': True, 'track_id': track_id})


@app.route('/api/track/<track_id>/split', methods=['POST'])
def api_split_track(track_id):
    """Split a track at a given beat into two tracks.

    Body: { "at_beat": float }
    Returns: { "left": track_id, "right": new_track_id }
    """
    engine = get_engine()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    data = request.get_json() or {}
    at_beat = float(data.get('at_beat', 0))

    track = engine.tracks[track_id]
    if at_beat <= 0 or at_beat >= track.total_beats():
        return jsonify({'error': 'Split point out of range'}), 400

    from core.note_formats import NoteEvent, Track as _Track

    left_notes = []
    right_notes = []
    for n in track.notes:
        if n.start_beat < at_beat:
            left_notes.append(n)
        else:
            right_notes.append(NoteEvent(
                pitch_hz=n.pitch_hz,
                duration_beats=n.duration_beats,
                velocity=n.velocity,
                start_beat=n.start_beat,
                is_rest=n.is_rest,
                raw_input=n.raw_input,
            ))

    new_id = _next_track_id(track.instrument_type, engine)
    with _lock:
        engine.push_history(track_id)
        track.notes = left_notes
        right_track = _Track(
            track_id=new_id,
            instrument_type=track.instrument_type,
            notes=right_notes,
            bpm=track.bpm,
            volume=track.volume,
            pan=track.pan,
            reverb=track.reverb,
            transpose_semitones=track.transpose_semitones,
            is_active=track.is_active,
            label=(track.label or track_id) + ' (R)',
        )
        engine.tracks[new_id] = right_track
        track.label = (track.label or track_id).rstrip(' (R)') + ' (L)'

    return jsonify({
        'ok': True,
        'left': track_to_dict(track_id, track),
        'right': track_to_dict(new_id, right_track),
    })


# ---------------------------------------------------------------------------
# Routes — Undo / Redo
# ---------------------------------------------------------------------------

@app.route('/api/undo', methods=['POST'])
def api_undo():
    """Undo last note change on a track.

    Body: { "track_id": "piano_1" }
    """
    data = request.get_json() or {}
    track_id = data.get('track_id', '')
    engine = get_engine()

    if not track_id:
        # Try all tracks, undo most recent
        return jsonify({'error': 'track_id is required'}), 400

    with _lock:
        ok = engine.undo(track_id)

    if not ok:
        return jsonify({'error': 'Nothing to undo'}), 400
    return jsonify({'ok': True, 'track_id': track_id,
                    'note_count': len(engine.tracks[track_id].notes)})


@app.route('/api/redo', methods=['POST'])
def api_redo():
    """Redo a previously undone change.

    Body: { "track_id": "piano_1" }
    """
    data = request.get_json() or {}
    track_id = data.get('track_id', '')
    engine = get_engine()

    if not track_id:
        return jsonify({'error': 'track_id is required'}), 400

    with _lock:
        ok = engine.redo(track_id)

    if not ok:
        return jsonify({'error': 'Nothing to redo'}), 400
    return jsonify({'ok': True, 'track_id': track_id,
                    'note_count': len(engine.tracks[track_id].notes)})


# ---------------------------------------------------------------------------
# Routes — AI Refinement
# ---------------------------------------------------------------------------

@app.route('/api/track/<track_id>/refine', methods=['POST'])
def api_refine_track(track_id):
    """Send existing track notes to Ollama with an instruction to improve them.

    Body: { "instruction": "Make this melody jazzier" }
    Returns: { ok, audio_url, note_count }
    """
    engine = get_engine()
    instruments = get_instruments()
    if track_id not in engine.tracks:
        return jsonify({'error': f'Track {track_id} not found'}), 404

    data = request.get_json() or {}
    instruction = data.get('instruction', '').strip()
    if not instruction:
        return jsonify({'error': 'instruction is required'}), 400

    track = engine.tracks[track_id]

    # Build context of existing notes for the LLM
    from core.note_formats import hz_to_midi, midi_to_scientific
    existing = []
    for n in track.notes[:64]:  # Limit context to 64 notes
        if n.is_rest:
            existing.append({'pitch': 'R', 'beats': round(n.duration_beats, 2)})
        else:
            midi = hz_to_midi(n.pitch_hz)
            name = midi_to_scientific(midi)
            existing.append({'pitch': name, 'beats': round(n.duration_beats, 2)})

    refine_prompt = (
        f'Here is an existing {track.instrument_type} track with {len(track.notes)} notes '
        f'at {track.bpm} BPM:\n'
        f'{json.dumps(existing)}\n\n'
        f'Instruction: {instruction}\n\n'
        f'Respond with the IMPROVED version using the same JSON format. '
        f'Keep the instrument as "{track.instrument_type}". '
        f'Return a "notes" array of {{\"pitch\": \"C4\", \"beats\": 1}} objects.'
    )

    try:
        from synthesis.ai_composer import _call_ollama, _notes_array_to_events
        spec = _call_ollama(refine_prompt)
        new_notes = spec.get('notes', [])
        if not new_notes:
            return jsonify({'error': 'LLM returned no notes'}), 400
        events = _notes_array_to_events(new_notes)
        if not events:
            return jsonify({'error': 'Could not parse LLM notes'}), 400
    except RuntimeError as e:
        return jsonify({'error': str(e)}), 503
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    with _lock:
        engine.push_history(track_id)
        track.notes = events

        # Render the updated track
        inst = instruments.get(track.instrument_type) or instruments.get('piano')
        wav_path = os.path.join(tempfile.gettempdir(), f'{track_id}.wav')
        engine.export_track_wav(track_id, inst, path=wav_path)

    return jsonify({
        'ok': True,
        'track_id': track_id,
        'note_count': len(events),
        'audio_url': f'/audio/{os.path.basename(wav_path)}',
    })


# ---------------------------------------------------------------------------
# Routes — MIDI Preview + Selective Import
# ---------------------------------------------------------------------------

@app.route('/api/upload/preview', methods=['POST'])
def api_upload_preview():
    """Parse a MIDI file and return metadata without loading into engine.

    Accepts multipart file upload.
    Returns: { ok, bpm, tracks: [{name, instrument, note_count, total_beats}] }
    """
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400

    f = request.files['file']
    if not f.filename:
        return jsonify({'error': 'Empty filename'}), 400

    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in ALLOWED_UPLOAD_EXTS:
        return jsonify({'error': f'Unsupported type {ext}'}), 400

    from werkzeug.utils import secure_filename
    upload_dir = os.path.join(tempfile.gettempdir(), 'music_uploads')
    os.makedirs(upload_dir, exist_ok=True)
    save_path = os.path.join(upload_dir, secure_filename(f.filename))
    f.save(save_path)

    try:
        from synthesis.song_builder import build_from_midi
        parsed = build_from_midi(save_path)
    except Exception as e:
        return jsonify({'error': f'Parse error: {e}'}), 400

    track_info = []
    bpm = 120.0
    for tid, track in parsed.items():
        bpm = track.bpm
        track_info.append({
            'original_id': tid,
            'instrument_type': track.instrument_type,
            'label': track.label or tid,
            'note_count': len(track.notes),
            'total_beats': round(track.total_beats(), 1),
        })

    return jsonify({
        'ok': True,
        'filename': f.filename,
        'save_path': save_path,
        'bpm': bpm,
        'tracks': track_info,
    })


@app.route('/api/upload/selective', methods=['POST'])
def api_upload_selective():
    """Load only selected tracks from a previously previewed MIDI file.

    Body: { "save_path": "/path/to/file.mid", "selected": ["piano_1", "drums_1"] }
    """
    data = request.get_json() or {}
    save_path = data.get('save_path', '')
    selected = set(data.get('selected', []))

    if not save_path or not os.path.isfile(save_path):
        return jsonify({'error': 'File not found — preview again'}), 404
    if not selected:
        return jsonify({'error': 'No tracks selected'}), 400

    try:
        from synthesis.song_builder import build_from_midi
        parsed = build_from_midi(save_path)
    except Exception as e:
        return jsonify({'error': f'Parse error: {e}'}), 400

    engine = get_engine()
    added: dict[str, object] = {}

    with _lock:
        for orig_id, track in parsed.items():
            if orig_id not in selected:
                continue
            new_id = _next_track_id(track.instrument_type, engine)
            track.track_id = new_id
            if not track.label or track.label == orig_id:
                track.label = f'{track.instrument_type.capitalize()} (MIDI)'
            engine.tracks[new_id] = track
            added[new_id] = track

    bpm = next(iter(added.values())).bpm if added else 120.0

    return jsonify({
        'ok': True,
        'bpm': bpm,
        'tracks': {tid: track_to_dict(tid, t) for tid, t in added.items()},
    })


# ---------------------------------------------------------------------------
# Routes — AI Song Generation
# ---------------------------------------------------------------------------

@app.route('/api/generate', methods=['POST'])
def api_generate():
    """Generate a multi-track song from a natural-language prompt + widgets.

    Body: {
        prompt:        str,
        instruments:   list[str],   // [] = let AI decide
        duration_bars: int,         // 4 / 8 / 16 / 32
        tempo:         str,         // "slow" | "medium" | "fast" | int
        key:           str,         // "auto" | "A minor" etc.
    }
    Returns: { ok, audio_url, bpm, description, tracks }
    """
    data   = request.get_json() or {}
    prompt = data.get('prompt', '').strip()
    if not prompt:
        return jsonify({'error': 'prompt is required'}), 400

    mode = data.get('mode', 'add')

    opts = {
        'instruments':    data.get('instruments', []),
        'duration_bars':  int(data.get('duration_bars', 8)),
        'tempo':          data.get('tempo', 'medium'),
        'key':            data.get('key', 'auto'),
    }

    engine      = get_engine()
    instruments = get_instruments()

    if mode == 'extend' and engine.tracks:
        parts = [f'{t.instrument_type} ({len(t.notes)} notes, {round(t.total_beats(),1)} beats)'
                 for t in engine.tracks.values()]
        opts['existing_context'] = ', '.join(parts)

    try:
        from synthesis.ai_composer import compose
        new_tracks, spec = compose(prompt, opts)
    except RuntimeError as e:
        return jsonify({'error': str(e)}), 503
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    added: dict[str, object] = {}

    with _lock:
        if mode == 'replace':
            engine.tracks.clear()

        for tid, track in new_tracks.items():
            real_id            = _next_track_id(track.instrument_type, engine)
            track.track_id     = real_id
            track.label        = track.label or real_id
            engine.tracks[real_id] = track
            added[real_id]     = track

        # Render only the generated tracks
        gen_ids    = set(added.keys())
        prev_active = {tid: t.is_active for tid, t in engine.tracks.items()}
        for tid, t in engine.tracks.items():
            t.is_active = tid in gen_ids

        wav_path = os.path.join(tempfile.gettempdir(), 'generated.wav')
        engine.export_orchestra_wav(instruments, path=wav_path)

        for tid, t in engine.tracks.items():
            t.is_active = prev_active.get(tid, True)
        for tid in gen_ids:
            if tid in engine.tracks:
                engine.tracks[tid].is_active = True

    return jsonify({
        'ok':          True,
        'audio_url':   '/audio/generated.wav',
        'bpm':         spec.get('bpm', 120),
        'description': spec.get('description', ''),
        'key':         spec.get('key', ''),
        'tracks':      {tid: track_to_dict(tid, t) for tid, t in added.items()},
    })


# ---------------------------------------------------------------------------
# Routes — MusicGen (hardware-agnostic direct audio generation)
# ---------------------------------------------------------------------------

MUSICGEN_AUDIO_DIR = os.path.join(ROOT, 'exports')
os.makedirs(MUSICGEN_AUDIO_DIR, exist_ok=True)


@app.route('/api/musicgen', methods=['POST'])
def api_musicgen():
    """Generate audio directly via MusicGen (text → WAV, no note synthesis).

    Body: {
        prompt:         str,
        duration:       int   (seconds, 5-30),
        guidance_scale: float (1.0-10.0, default 3.0),
        model_variant:  str   ("small"|"medium", default "small"),
    }
    Returns: { ok, audio_url, path, device }
    """
    data    = request.get_json() or {}
    prompt  = data.get('prompt', '').strip()
    if not prompt:
        return jsonify({'error': 'prompt is required'}), 400

    mode = data.get('mode', 'new')

    mg_engine = get_engine()
    if (data.get('context_aware') or mode != 'new') and mg_engine.tracks:
        inst_names = list({t.instrument_type for t in mg_engine.tracks.values()})
        context_prefix = f'For a piece featuring {", ".join(inst_names)}: '
        prompt = context_prefix + prompt

    duration = max(3, min(60, int(data.get('duration', 10))))

    # Append quality guidance so all instruments stay consistent for the full duration.
    # MusicGen works best with explicit descriptors about continuity and balance.
    prompt = (
        f'{prompt}, all instruments playing consistently throughout, '
        f'full {duration}-second arrangement, balanced mix, '
        'steady rhythm section, continuous melody'
    )

    from synthesis.ai_music_gen import MusicParams, generate_music, detect_device
    params = MusicParams(
        prompt         = prompt,
        duration       = duration,
        guidance_scale = float(data.get('guidance_scale', 3.0)),
        model_variant  = data.get('model_variant', 'small'),
        output_dir     = MUSICGEN_AUDIO_DIR,
    )

    try:
        path = generate_music(params)
    except ImportError:
        return jsonify({
            'error': 'MusicGen requires optional dependencies (not installed).',
            'needs_install': True,
            'install_cmd': 'pip install transformers torch',
        }), 503
    except RuntimeError as e:
        return jsonify({'error': str(e)}), 503
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    if mode in ('mix', 'append'):
        import scipy.io.wavfile as wf
        import numpy as np, time as _time

        mix_instruments = get_instruments()
        mix_engine = get_engine()
        orch_tmp = os.path.join(tempfile.gettempdir(), 'orch_for_mix.wav')
        with _lock:
            mix_engine.export_orchestra_wav(mix_instruments, path=orch_tmp)

        if os.path.isfile(orch_tmp):
            sr1, d1 = wf.read(orch_tmp)
            sr2, d2 = wf.read(path)
            d1 = d1.astype(np.float32) / 32768.0
            d2 = d2.astype(np.float32) / 32768.0
            if d1.ndim == 1: d1 = np.column_stack([d1, d1])
            if d2.ndim == 1: d2 = np.column_stack([d2, d2])

            if mode == 'mix':
                max_len = max(len(d1), len(d2))
                d1 = np.pad(d1, ((0, max_len - len(d1)), (0, 0)))
                d2 = np.pad(d2, ((0, max_len - len(d2)), (0, 0)))
                result = np.clip((d1 + d2) / 2, -1.0, 1.0)
            else:  # append
                result = np.concatenate([d1, d2], axis=0)

            out_name = f'musicgen_mixed_{int(_time.time())}.wav'
            out_path = os.path.join(MUSICGEN_AUDIO_DIR, out_name)
            wf.write(out_path, sr1, (result * 32767).astype(np.int16))
            path = out_path

    filename = os.path.basename(path)
    return jsonify({
        'ok':        True,
        'audio_url': f'/exports/{filename}',
        'device':    detect_device(),
    })


@app.route('/api/musicgen/health', methods=['GET'])
def api_musicgen_health():
    """Return MusicGen model status and hardware info."""
    from synthesis.ai_music_gen import get_health
    return jsonify(get_health())


@app.route('/exports/<filename>')
def serve_export(filename):
    """Serve MusicGen exported audio files."""
    path = os.path.join(MUSICGEN_AUDIO_DIR, filename)
    if not os.path.isfile(path):
        return jsonify({'error': 'File not found'}), 404
    return send_file(path, mimetype='audio/wav')


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    print('Music Orchestra Studio — Web Interface')
    print('Open: http://localhost:5001')
    app.run(debug=False, host='0.0.0.0', port=5001)
