"""
interface/cli.py
Argparse-based CLI for the Music Orchestra Studio.

Usage examples:
    python main.py list
    python main.py list piano
    python main.py play piano fur_elise
    python main.py play piano fur_elise --bpm 120
    python main.py play --all
    python main.py solo violin canon_in_d
    python main.py notes piano "C4 D4 E4 G4"
    python main.py notes guitar "E3:0.5 G3:0.5 A3:1"
    python main.py synth --chords "Am G C F" --bpm 120
    python main.py synth --tab "e|--0--2--3--|"
    python main.py synth --midi song.mid
    python main.py export piano fur_elise output.wav
    python main.py compose "slow jazz trio" --bars 8 --tempo slow
    python main.py musicgen "ambient piano" --duration 15 --output ambient.wav
    python main.py ui
"""

from __future__ import annotations
import argparse
import sys
import os

# Resolve project root
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


# ---------------------------------------------------------------------------
# Instrument registry
# ---------------------------------------------------------------------------

def get_all_instruments() -> dict:
    from instruments.piano.piano import Piano
    from instruments.violin.violin import Violin
    from instruments.cello.cello import Cello
    from instruments.flute.flute import Flute
    from instruments.saxophone.saxophone import Saxophone
    from instruments.trumpet.trumpet import Trumpet
    from instruments.guitar.guitar import Guitar
    from instruments.bass.bass import Bass
    from instruments.drums.drums import Drums
    return {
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


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------

def cmd_list(args, instruments: dict) -> None:
    """List all available tunes per instrument (or for a specific one)."""
    targets = [args.instrument] if args.instrument else sorted(instruments.keys())
    for name in targets:
        inst = instruments.get(name)
        if inst is None:
            print(f'Unknown instrument: {name}')
            continue
        tunes = inst.get_tune_names()
        print(f'\n{name.upper()} ({len(tunes)} tunes):')
        for t in tunes:
            print(f'  • {t}')
    print()


def cmd_play(args, instruments: dict) -> None:
    """Play a preset tune on one instrument (solo) or all (orchestra)."""
    from core.orchestra import OrchestraEngine

    engine = OrchestraEngine()

    if args.all:
        # Orchestra: load default tune for each instrument
        for name, inst in instruments.items():
            tune_names = inst.get_tune_names()
            default_tune = tune_names[0]
            track = inst.build_track(default_tune, bpm=args.bpm, track_id=f'{name}_1')
            engine.add_track(track)
        print(f'Playing orchestra at {args.bpm} BPM ...')
        engine.play_all(instruments, blocking=True)
    else:
        name = args.instrument
        tune = args.tune
        inst = instruments.get(name)
        if inst is None:
            print(f'Unknown instrument: {name}. Available: {", ".join(instruments.keys())}')
            sys.exit(1)
        if tune not in inst.get_tunes():
            print(f'Unknown tune {tune!r}. Available for {name}: {", ".join(inst.get_tune_names())}')
            sys.exit(1)
        track = inst.build_track(tune, bpm=args.bpm, track_id=f'{name}_1')
        engine.add_track(track)
        print(f'Playing [{name}] {tune} at {args.bpm} BPM ...')
        engine.play_track(f'{name}_1', inst, blocking=True)
    print('Done.')


def cmd_solo(args, instruments: dict) -> None:
    """Alias for play with a specific instrument and tune."""
    args.all = False
    cmd_play(args, instruments)


def cmd_notes(args, instruments: dict) -> None:
    """Play custom notes on an instrument."""
    from core.orchestra import OrchestraEngine
    from core.note_formats import parse_note_sequence, Track

    name = args.instrument
    inst = instruments.get(name)
    if inst is None:
        print(f'Unknown instrument: {name}')
        sys.exit(1)

    note_text = ' '.join(args.notes)
    try:
        notes = parse_note_sequence(note_text, default_duration=args.duration)
    except ValueError as e:
        print(f'Error parsing notes: {e}')
        sys.exit(1)

    track = Track(
        track_id=f'{name}_1', instrument_type=name,
        notes=notes, bpm=args.bpm,
    )
    engine = OrchestraEngine()
    engine.add_track(track)
    print(f'Playing notes on [{name}]: {note_text}')
    engine.play_track(f'{name}_1', inst, blocking=True)
    print('Done.')


def cmd_synth(args, instruments: dict) -> None:
    """Synthesize from tab, chord sequence, or MIDI file."""
    from core.orchestra import OrchestraEngine
    from synthesis.song_builder import auto_build, build_from_tab, build_from_chords, build_from_midi

    engine = OrchestraEngine()

    if args.tab:
        tracks = build_from_tab(args.tab, bpm=args.bpm, instrument='guitar')
        label = f'tab: {args.tab[:40]}'
    elif args.chords:
        tracks = build_from_chords(args.chords, bpm=args.bpm, instrument='piano',
                                   beats_per_chord=args.beats_per_chord,
                                   add_bass=args.bass, add_drums=args.drums)
        label = f'chords: {args.chords}'
    elif args.midi:
        tracks = build_from_midi(args.midi, bpm_override=args.bpm if args.bpm != 120.0 else None)
        label = f'MIDI: {args.midi}'
    else:
        print('Provide --tab, --chords, or --midi')
        sys.exit(1)

    if not tracks:
        print('No tracks could be built from input.')
        sys.exit(1)

    for track in tracks.values():
        engine.add_track(track)

    print(f'Synthesizing {label} ...')
    print(f'Tracks: {list(tracks.keys())}')
    engine.play_all(instruments, blocking=True)
    print('Done.')


def cmd_export(args, instruments: dict) -> None:
    """Export a tune or synthesis to WAV."""
    from core.orchestra import OrchestraEngine

    engine = OrchestraEngine()
    name = args.instrument
    tune = args.tune
    output = args.output or f'{name}_{tune}.wav'
    inst = instruments.get(name)
    if inst is None:
        print(f'Unknown instrument: {name}')
        sys.exit(1)
    track = inst.build_track(tune, bpm=args.bpm, track_id=f'{name}_1')
    engine.add_track(track)
    path = engine.export_track_wav(f'{name}_1', inst, path=output)
    print(f'Exported to: {path}')


# ---------------------------------------------------------------------------
# COMPOSE command (Ollama LLM)
# ---------------------------------------------------------------------------

def cmd_compose(args, instruments: dict) -> None:
    """Generate a multi-track piece via Ollama and play/export it."""
    try:
        from synthesis.ai_composer import compose
    except ImportError as e:
        print(f'Import error: {e}')
        sys.exit(1)

    prompt = ' '.join(args.prompt)
    opts = {
        'duration_bars': args.bars,
        'tempo':         args.tempo,
        'key':           args.key or 'auto',
        'instruments':   args.instruments or [],
    }

    print(f'Composing: "{prompt}" ...')
    print(f'  bars={args.bars}  tempo={args.tempo}  key={args.key or "auto"}')
    if args.instruments:
        print(f'  instruments: {", ".join(args.instruments)}')

    try:
        tracks, spec = compose(prompt, opts)
    except RuntimeError as e:
        print(f'\nError: {e}')
        sys.exit(1)
    except ValueError as e:
        print(f'\nComposition failed: {e}')
        sys.exit(1)

    print(f'\nGenerated: {spec.get("key", "?")} — {spec.get("description", "")}')
    print(f'BPM: {spec.get("bpm", "?")}')
    print(f'Tracks: {list(tracks.keys())}')

    from core.orchestra import OrchestraEngine
    engine = OrchestraEngine()
    for track in tracks.values():
        engine.add_track(track)

    if args.output:
        path = engine.export_orchestra_wav(instruments, path=args.output)
        print(f'\nExported to: {path}')
    elif not args.no_play:
        print('\nPlaying...')
        engine.play_all(instruments, blocking=True)
        print('Done.')
    else:
        print('(--no-play set; use --output to save)')


# ---------------------------------------------------------------------------
# MUSICGEN command
# ---------------------------------------------------------------------------

def cmd_musicgen(args, _instruments: dict) -> None:
    """Generate audio via MusicGen and play/export it."""
    try:
        from synthesis.ai_music_gen import generate_audio
    except ImportError as e:
        print(f'Import error: {e}\nInstall with: pip install transformers accelerate')
        sys.exit(1)

    prompt = ' '.join(args.prompt)
    print(f'Generating {args.duration}s of audio: "{prompt}"')
    print('(First run downloads the model ~1 GB — subsequent runs are fast)')

    try:
        wav_path = generate_audio(
            prompt=prompt,
            duration=args.duration,
            temperature=args.temperature,
        )
    except Exception as e:
        print(f'\nMusicGen error: {e}')
        sys.exit(1)

    print(f'\nGenerated: {wav_path}')

    output = args.output
    if output and output != wav_path:
        import shutil
        shutil.copy(wav_path, output)
        print(f'Copied to: {output}')
        wav_path = output

    if not args.no_play:
        try:
            import sounddevice as sd
            import soundfile as sf
            data, sr = sf.read(wav_path)
            print('Playing...')
            sd.play(data, samplerate=sr)
            sd.wait()
            print('Done.')
        except Exception as e:
            print(f'Playback failed: {e}')
            print(f'Audio saved at: {wav_path}')


# ---------------------------------------------------------------------------
# FORMATS help command
# ---------------------------------------------------------------------------

FORMATS_HELP = """
╔══════════════════════════════════════════════════════════════════╗
║              NOTE FORMAT REFERENCE                               ║
╚══════════════════════════════════════════════════════════════════╝

Formats are auto-detected. Mix freely in the same sequence.

  FORMAT          EXAMPLES                 NOTES
  ─────────────── ──────────────────────── ────────────────────────
  Scientific      C4  D#5  Eb3  F#2        Standard pitch notation
  MIDI number     60  72   45   36          0–127, middle C = 60
  Frequency Hz    440.0  261.63  329.63     Must include decimal point
  Solfège         Do4  Re  Mi4  Sol         Octave optional (default 4)
  ABC notation    C  d  e'  C,  ^F         Lowercase = octave 5
  Rest            R  _                     Silence

DURATION  — append :<beats> after any note
  C4:2       → C4 held for 2 beats
  R:0.5      → silence for half a beat
  E4:0.25    → 16th note (at BPM=120, quarter note = 1 beat)

SPEED (velocity)  — append :<beats>:<speed> (speed multiplier, default 1.0)
  C4:1:2.0   → C4, 1 beat, plays 2× faster (staccato)
  G4:2:0.5   → G4, 2 beats, plays 2× slower (legato)

CHORD SYMBOLS (for --chords / save --chords)
  Triads:  Am  G  C  F  Bdim  Faug  Esus2  Gsus4
  7ths:    Cmaj7  D7  G7  Am7  Bm7b5  Fmaj7  Edim7
  Others:  Cadd9  D9  G11  A13  Dm6  E7sus4

GUITAR TAB (for --tab / save --tab)
  Full 6-line:                   Single-line (high e string):
    e|--0--2--3--|                  e|0-2-3-5-7|   or just  0-2-3-5-7
    B|--1--3-----|
    G|--0--2-----|
    D|--2--0-----|
    A|--3--------|
    E|--0--------|

EXAMPLES
  python3 main.py notes piano "C4 E4 G4 C5:2"
  python3 main.py notes violin "Do4 Re4 Mi4:2 R:0.5 Sol4"
  python3 main.py notes piano "60 64 67 72:2"           # MIDI
  python3 main.py notes flute "261.63 293.66 329.63"    # Hz
  python3 main.py notes guitar "E3:0.5 G3:0.5 A3:1 B3:0.5 E4:2"
  python3 main.py synth --chords "Am G C F" --bpm 100
  python3 main.py synth --tab "e|0-2-3-5|" --bpm 120

SAVING CUSTOM TUNES
  python3 main.py save piano my_song "C4:1 E4:1 G4:2 C5:4"
  python3 main.py save violin waltz "D5:2 A4:1 B4:1 G4:2 A4:2"
  python3 main.py save piano jazz_walk --chords "Dm7 G7 Cmaj7 Am7"
  python3 main.py save guitar riff --tab "e|0-2-3-5-7|"
  python3 main.py list piano          # your tune appears here
  python3 main.py play piano my_song  # play it
  python3 main.py delete piano my_song  # remove it
"""


def cmd_formats(_args, _instruments: dict) -> None:
    print(FORMATS_HELP)


# ---------------------------------------------------------------------------
# SAVE command
# ---------------------------------------------------------------------------

def cmd_save(args, instruments: dict) -> None:
    """Save a custom tune to an instrument's persistent tune list."""
    name = args.instrument
    tune_name = args.tune_name
    inst = instruments.get(name)
    if inst is None:
        print(f'Unknown instrument: {name}. Available: {", ".join(instruments.keys())}')
        sys.exit(1)

    # Resolve BPM
    bpm = args.bpm or 120.0

    # Build note list from the input source
    if args.notes:
        # Raw note sequence: "C4:1 E4:1 G4:2"
        note_text = ' '.join(args.notes)
        raw = _notes_to_raw_tuples(note_text, default_duration=args.duration)
        source_desc = f'notes: {note_text}'

    elif args.chords:
        # Chord sequence: "Am G C F"
        from synthesis.chord_parser import parse_chord_sequence
        track = parse_chord_sequence(
            args.chords, beats_per_chord=args.beats_per_chord,
            instrument=name, bpm=bpm,
        )
        raw = _track_to_raw_tuples(track)
        source_desc = f'chords: {args.chords}'

    elif args.tab:
        # Guitar tab
        from synthesis.song_builder import build_from_tab
        tracks = build_from_tab(args.tab, bpm=bpm, instrument=name)
        if not tracks:
            print('Could not parse tab.')
            sys.exit(1)
        first_track = next(iter(tracks.values()))
        raw = _track_to_raw_tuples(first_track)
        source_desc = f'tab: {args.tab[:40]}'

    else:
        print('Provide notes, --chords, or --tab. See: python3 main.py formats')
        sys.exit(1)

    if not raw:
        print('No notes were parsed. Nothing saved.')
        sys.exit(1)

    # Check for overwrite
    existing = inst.load_user_tunes()
    builtin = inst.get_tunes()
    if tune_name in builtin:
        print(f'Warning: "{tune_name}" is a built-in tune name. Saving as user tune will override it for this instrument.')
    if tune_name in existing:
        if not args.yes:
            answer = input(f'Tune "{tune_name}" already exists. Overwrite? [y/N] ').strip().lower()
            if answer != 'y':
                print('Cancelled.')
                return

    path = inst.save_user_tune(tune_name, raw)
    print(f'Saved "{tune_name}" to [{name}] ({len(raw)} note events) → {path}')
    print(f'Source: {source_desc}')
    print(f'\nPlay it:   python3 main.py play {name} {tune_name}')
    print(f'List all:  python3 main.py list {name}')


def _notes_to_raw_tuples(note_text: str, default_duration: float = 1.0) -> list[tuple]:
    """Parse a note sequence string into (note_str, duration, velocity) tuples."""
    from core.note_formats import detect_format, midi_to_scientific, hz_to_midi
    raw = []
    for token in note_text.split():
        parts = token.split(':')
        note_str = parts[0]
        dur  = float(parts[1]) if len(parts) > 1 else default_duration
        vel  = float(parts[2]) if len(parts) > 2 else 0.8
        # Normalise to scientific notation for readability in JSON
        try:
            fmt = detect_format(note_str)
            if fmt == 'rest':
                canonical = 'R'
            elif fmt == 'midi':
                canonical = midi_to_scientific(int(note_str))
            elif fmt == 'hz':
                canonical = midi_to_scientific(hz_to_midi(float(note_str)))
            elif fmt in ('solfege', 'abc'):
                from core.note_formats import parse_note
                ne = parse_note(note_str)
                canonical = midi_to_scientific(hz_to_midi(ne.pitch_hz))
            else:
                canonical = note_str  # scientific — keep as-is
        except Exception:
            canonical = note_str
        raw.append((canonical, dur, vel))
    return raw


def _track_to_raw_tuples(track) -> list[tuple]:
    """Convert a Track's NoteEvents back to (note_str, duration, velocity) tuples."""
    from core.note_formats import midi_to_scientific, hz_to_midi
    raw = []
    for note in sorted(track.notes, key=lambda n: n.start_beat):
        if note.is_rest:
            raw.append(('R', note.duration_beats, note.velocity))
        else:
            name = midi_to_scientific(hz_to_midi(note.pitch_hz))
            raw.append((name, note.duration_beats, note.velocity))
    return raw


# ---------------------------------------------------------------------------
# DELETE command
# ---------------------------------------------------------------------------

def cmd_delete(args, instruments: dict) -> None:
    """Delete a user-saved tune from an instrument."""
    name = args.instrument
    tune_name = args.tune_name
    inst = instruments.get(name)
    if inst is None:
        print(f'Unknown instrument: {name}')
        sys.exit(1)

    # Cannot delete built-in tunes
    if tune_name in inst.get_tunes():
        print(f'"{tune_name}" is a built-in tune and cannot be deleted.')
        sys.exit(1)

    if inst.delete_user_tune(tune_name):
        print(f'Deleted "{tune_name}" from [{name}].')
    else:
        print(f'Tune "{tune_name}" not found in user tunes for [{name}].')
        user_tunes = list(inst.load_user_tunes().keys())
        if user_tunes:
            print(f'Your saved tunes: {", ".join(user_tunes)}')
        else:
            print('No user tunes saved for this instrument yet.')


# ---------------------------------------------------------------------------
# Parser setup
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='main.py',
        description='Music Orchestra Studio — CLI',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py list
  python main.py list piano
  python main.py play piano fur_elise
  python main.py play piano fur_elise --bpm 138
  python main.py play --all --bpm 100
  python main.py notes piano "C4 D4:2 E4 G4:0.5"
  python main.py notes guitar "E3:0.5 G3 A3 B3"
  python main.py synth --chords "Am G C F" --bpm 120
  python main.py synth --chords "Dm G7 Cmaj7 Am" --no-drums
  python main.py synth --tab "e|0-2-3-5|"
  python main.py synth --midi song.mid
  python main.py export piano fur_elise --output fur_elise.wav
  python main.py compose "slow jazz trio" --bars 8 --tempo slow
  python main.py compose "upbeat reggae" --bars 16 --output reggae.wav
  python main.py compose "baroque counterpoint" --instruments piano violin cello
  python main.py musicgen "electronic ambient with synth pads" --duration 15
  python main.py musicgen "jazz piano solo" --duration 20 --output jazz.wav
  python main.py formats
  python main.py save piano my_ballad "C4:1 E4:1 G4:2 C5:4"
  python main.py save piano jazz_chords --chords "Am7 D7 Gmaj7"
  python main.py save guitar my_riff --tab "e|0-2-3-5-7|"
  python main.py delete piano my_ballad
  python main.py ui
        """
    )
    parser.add_argument('--bpm', type=float, default=120.0, help='Tempo in BPM')

    sub = parser.add_subparsers(dest='command')

    # list
    p_list = sub.add_parser('list', help='List available tunes')
    p_list.add_argument('instrument', nargs='?', help='Instrument name (optional)')

    # play
    p_play = sub.add_parser('play', help='Play a preset tune or full orchestra')
    p_play.add_argument('instrument', nargs='?', help='Instrument name')
    p_play.add_argument('tune', nargs='?', help='Tune name')
    p_play.add_argument('--all', action='store_true', help='Play all instruments together')
    p_play.add_argument('--bpm', type=float, help='Tempo override')

    # solo (alias)
    p_solo = sub.add_parser('solo', help='Play a single instrument')
    p_solo.add_argument('instrument', help='Instrument name')
    p_solo.add_argument('tune', help='Tune name')
    p_solo.add_argument('--bpm', type=float, help='Tempo override')

    # notes
    p_notes = sub.add_parser('notes', help='Play custom note sequence')
    p_notes.add_argument('instrument', help='Instrument name')
    p_notes.add_argument('notes', nargs='+', help='Space-separated notes (C4 D4 E4 etc.)')
    p_notes.add_argument('--duration', type=float, default=1.0, help='Default note duration in beats')
    p_notes.add_argument('--bpm', type=float, help='Tempo override')

    # synth
    p_synth = sub.add_parser('synth', help='Synthesize from tab/chords/MIDI')
    src = p_synth.add_mutually_exclusive_group(required=True)
    src.add_argument('--tab',    metavar='TAB',    help='Guitar tab text')
    src.add_argument('--chords', metavar='CHORDS', help='Chord sequence (e.g. "Am G C F")')
    src.add_argument('--midi',   metavar='FILE',   help='MIDI file path')
    p_synth.add_argument('--beats-per-chord', type=float, default=4.0, dest='beats_per_chord')
    p_synth.add_argument('--no-bass',  dest='bass',  action='store_false', default=True)
    p_synth.add_argument('--no-drums', dest='drums', action='store_false', default=True)
    p_synth.add_argument('--bpm', type=float, help='Tempo override')

    # export
    p_export = sub.add_parser('export', help='Export tune to WAV')
    p_export.add_argument('instrument', help='Instrument name')
    p_export.add_argument('tune', help='Tune name')
    p_export.add_argument('--output', '-o', help='Output WAV file path')
    p_export.add_argument('--bpm', type=float, help='Tempo override')

    # formats
    sub.add_parser('formats', help='Show note format reference (scientific, MIDI, solfège, etc.)')

    # save
    p_save = sub.add_parser('save', help='Save a custom tune to an instrument')
    p_save.add_argument('instrument', help='Instrument name (piano, violin, guitar, ...)')
    p_save.add_argument('tune_name',  help='Name to save the tune as')
    p_save.add_argument('notes', nargs='*',
                        help='Note sequence: "C4:1 E4:1 G4:2" (omit if using --chords or --tab)')
    src_s = p_save.add_mutually_exclusive_group()
    src_s.add_argument('--chords', metavar='CHORDS',
                       help='Save from chord sequence: "Am G C F"')
    src_s.add_argument('--tab',    metavar='TAB',
                       help='Save from guitar tab: "e|0-2-3-5|"')
    p_save.add_argument('--duration', type=float, default=1.0,
                        help='Default note duration in beats (default 1.0)')
    p_save.add_argument('--beats-per-chord', type=float, default=4.0, dest='beats_per_chord',
                        help='Beats per chord when using --chords (default 4)')
    p_save.add_argument('--bpm', type=float, default=120.0, help='BPM for chord/tab parsing')
    p_save.add_argument('-y', '--yes', action='store_true', help='Overwrite without prompting')

    # delete
    p_del = sub.add_parser('delete', help='Delete a user-saved tune from an instrument')
    p_del.add_argument('instrument', help='Instrument name')
    p_del.add_argument('tune_name',  help='Tune name to delete')

    # compose (Ollama LLM)
    p_compose = sub.add_parser('compose', help='Generate a piece via Ollama LLM (requires: ollama serve)')
    p_compose.add_argument('prompt', nargs='+', help='Description of the music to generate')
    p_compose.add_argument('--bars',        type=int,   default=8,      help='Length in bars (default 8)')
    p_compose.add_argument('--tempo',       default='medium',
                           choices=['slow', 'medium', 'fast'],          help='Tempo preset (default medium)')
    p_compose.add_argument('--key',         default=None,               help='Key, e.g. "C major" or "A minor"')
    p_compose.add_argument('--instruments', nargs='+', metavar='INST',  help='Restrict to specific instruments')
    p_compose.add_argument('--output', '-o',                            help='Export mix to this WAV file path')
    p_compose.add_argument('--no-play',     action='store_true',        help='Do not play audio (useful with --output)')

    # musicgen (HuggingFace MusicGen)
    p_mgen = sub.add_parser('musicgen', help='Generate audio via MusicGen (requires: transformers torch)')
    p_mgen.add_argument('prompt', nargs='+',  help='Text description of the audio to generate')
    p_mgen.add_argument('--duration',   type=int,   default=10,   help='Duration in seconds (default 10)')
    p_mgen.add_argument('--temperature', type=float, default=1.0, help='Sampling temperature (default 1.0)')
    p_mgen.add_argument('--output', '-o',                         help='Save WAV to this path')
    p_mgen.add_argument('--no-play', action='store_true',         help='Do not play audio after generation')

    # ui
    sub.add_parser('ui', help='Launch interactive terminal UI')

    return parser


def run_cli(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return

    # Load instruments (lazy, only when needed)
    instruments = get_all_instruments()

    # Resolve BPM (subparser overrides global)
    if hasattr(args, 'bpm') and args.bpm is None:
        args.bpm = 120.0

    dispatch = {
        'list':     cmd_list,
        'play':     cmd_play,
        'solo':     cmd_solo,
        'notes':    cmd_notes,
        'synth':    cmd_synth,
        'export':   cmd_export,
        'compose':  cmd_compose,
        'musicgen': cmd_musicgen,
        'formats':  cmd_formats,
        'save':     cmd_save,
        'delete':   cmd_delete,
    }

    if args.command == 'ui':
        from interface.ui import OrchestraUI
        ui = OrchestraUI(instruments)
        ui.run()
    elif args.command in dispatch:
        dispatch[args.command](args, instruments)
    else:
        parser.print_help()
