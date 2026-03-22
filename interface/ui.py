"""
interface/ui.py
Interactive terminal UI using Rich + prompt_toolkit.

Commands:
  play <instrument> <tune>     — solo play
  play --all                   — orchestra
  stop                         — stop playback
  toggle <instrument>          — enable/disable track
  add <instrument> [id]        — add new instance of instrument
  remove <track_id>            — remove a track instance
  volume <track_id> <0-100>    — set volume
  pan <track_id> <-100..100>   — set pan
  reverb <track_id> <0-100>    — set reverb
  bpm <track_id> <value>       — set BPM
  transpose <track_id> <semi>  — transpose by semitones
  notes <instrument> <notes>   — play custom note sequence
  synth --chords "Am G C F"    — synthesize from chords
  synth --tab "e|0-2-3|"       — synthesize from tab
  list [instrument]            — show available tunes
  tracks                       — show all active tracks
  help                         — show this help
  quit / exit                  — exit
"""

from __future__ import annotations
import threading
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.layout import Layout
from rich.live import Live
from rich.text import Text
from rich.columns import Columns
from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.styles import Style

from core.orchestra import OrchestraEngine
from core.note_formats import Track


INSTRUMENT_COLORS = {
    'piano':     'bright_white',
    'violin':    'bright_yellow',
    'cello':     'yellow',
    'flute':     'bright_cyan',
    'saxophone': 'bright_magenta',
    'trumpet':   'bright_red',
    'guitar':    'bright_green',
    'bass':      'green',
    'drums':     'bright_blue',
}

BANNER = """
 ╔═══════════════════════════════════════════╗
 ║        MUSIC ORCHESTRA STUDIO             ║
 ║  9 instruments · multi-format notes       ║
 ║  Type 'help' for commands, 'quit' to exit ║
 ╚═══════════════════════════════════════════╝
"""


class OrchestraUI:
    def __init__(self, instruments: dict | None = None):
        self.console = Console()
        self.engine  = OrchestraEngine()
        self.instruments = instruments or self._load_instruments()
        self._status_msg = 'Ready.'
        self._lock = threading.Lock()

        # Pre-load default tracks (one per instrument, inactive by default)
        self._track_counters: dict[str, int] = {}
        for name, inst in self.instruments.items():
            tid = self._add_track(name, inst.get_tune_names()[0], active=False)

    # ------------------------------------------------------------------
    # Instrument loading
    # ------------------------------------------------------------------

    def _load_instruments(self) -> dict:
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

    def _add_track(self, instrument_name: str, tune_name: str,
                   active: bool = True, bpm: float = 120.0) -> str:
        """Create and register a new track. Returns track_id."""
        inst = self.instruments.get(instrument_name)
        if inst is None:
            raise ValueError(f'Unknown instrument: {instrument_name}')
        n = self._track_counters.get(instrument_name, 0) + 1
        self._track_counters[instrument_name] = n
        track_id = f'{instrument_name}_{n}'
        tunes = inst.get_tunes()
        if tune_name not in tunes:
            tune_name = list(tunes.keys())[0]
        track = inst.build_track(tune_name, bpm=bpm, track_id=track_id)
        track.is_active = active
        track.label = f'{instrument_name} #{n}'
        self.engine.add_track(track)
        return track_id

    # ------------------------------------------------------------------
    # Display
    # ------------------------------------------------------------------

    def _build_tracks_table(self) -> Table:
        table = Table(title='Active Tracks', border_style='dim', show_lines=True)
        table.add_column('ID', style='dim', width=14)
        table.add_column('Instrument', width=12)
        table.add_column('On', width=4)
        table.add_column('Vol', width=5)
        table.add_column('Pan', width=5)
        table.add_column('BPM', width=5)
        table.add_column('Rev', width=5)
        table.add_column('Transp', width=7)

        for track_id, track in sorted(self.engine.tracks.items()):
            color = INSTRUMENT_COLORS.get(track.instrument_type, 'white')
            on_off = Text('ON ', style='bold green') if track.is_active else Text('off', style='dim red')
            table.add_row(
                Text(track_id, style=color),
                Text(track.instrument_type, style=color),
                on_off,
                f'{int(track.volume * 100)}%',
                f'{int(track.pan * 100):+d}',
                str(int(track.bpm)),
                f'{int(track.reverb * 100)}%',
                f'{track.transpose_semitones:+d}st',
            )
        return table

    def _build_status_panel(self) -> Panel:
        playing = self.engine.is_playing()
        status_color = 'green' if playing else 'yellow'
        status_text = '▶ PLAYING' if playing else '■ STOPPED'
        content = (
            f'[{status_color}]{status_text}[/]\n\n'
            f'{self._status_msg}\n\n'
            f'[dim]Instruments: {len(self.instruments)} loaded[/]\n'
            f'[dim]Tracks:      {len(self.engine.tracks)} total[/]\n'
            f'[dim]Active:      {sum(1 for t in self.engine.tracks.values() if t.is_active)} active[/]'
        )
        return Panel(content, title='Status', border_style='blue', width=30)

    def _build_help_panel(self) -> Panel:
        lines = [
            '[bold]play[/] piano fur_elise          solo',
            '[bold]play[/] --all                     orchestra',
            '[bold]stop[/]                           stop',
            '[bold]toggle[/] piano_1                 on/off',
            '[bold]volume[/] piano_1 80              0-100%',
            '[bold]bpm[/] piano_1 138               set tempo',
            '[bold]pan[/] violin_1 -30              -100..100',
            '[bold]notes[/] piano "C4 D4 E4"        custom notes',
            '[bold]synth[/] --chords "Am G C F"     chords',
            '[bold]synth[/] --tab "e|0-2-3|"        tab',
            '[bold]add[/] violin                    new instance',
            '[bold]tracks[/]                        show tracks',
            '[bold]list[/] piano                    tunes',
            '[bold]quit[/]                          exit',
        ]
        return Panel('\n'.join(lines), title='Commands', border_style='dim', width=44)

    def _print_layout(self) -> None:
        """Print the current layout to console (static refresh)."""
        self.console.print()
        table = self._build_tracks_table()
        status = self._build_status_panel()
        help_p = self._build_help_panel()
        self.console.print(Columns([table, status]))
        self.console.print()

    # ------------------------------------------------------------------
    # Command handling
    # ------------------------------------------------------------------

    def handle(self, cmd_str: str) -> None:
        parts = cmd_str.strip().split()
        if not parts:
            return
        verb = parts[0].lower()

        try:
            if verb in ('quit', 'exit', 'q'):
                self.engine.stop()
                raise SystemExit(0)
            elif verb == 'help':
                self._print_layout()
            elif verb == 'tracks':
                self.console.print(self._build_tracks_table())
            elif verb == 'list':
                self._cmd_list(parts[1:])
            elif verb == 'play':
                self._cmd_play(parts[1:])
            elif verb == 'stop':
                self.engine.stop()
                self._status_msg = 'Stopped.'
            elif verb == 'toggle':
                self._cmd_toggle(parts[1:])
            elif verb == 'add':
                self._cmd_add(parts[1:])
            elif verb == 'remove':
                self._cmd_remove(parts[1:])
            elif verb == 'volume':
                self._cmd_set(parts[1:], 'volume')
            elif verb == 'pan':
                self._cmd_set(parts[1:], 'pan')
            elif verb == 'reverb':
                self._cmd_set(parts[1:], 'reverb')
            elif verb == 'bpm':
                self._cmd_set(parts[1:], 'bpm')
            elif verb == 'transpose':
                self._cmd_set(parts[1:], 'transpose')
            elif verb == 'notes':
                self._cmd_notes(parts[1:])
            elif verb == 'synth':
                self._cmd_synth(parts[1:])
            elif verb == 'export':
                self._cmd_export(parts[1:])
            else:
                self._status_msg = f'Unknown command: {verb}. Type "help".'
                self.console.print(f'[red]Unknown command: {verb}[/]. Type [bold]help[/].')
        except SystemExit:
            raise
        except Exception as e:
            self._status_msg = f'Error: {e}'
            self.console.print(f'[red]Error:[/] {e}')

    def _cmd_list(self, args: list[str]) -> None:
        targets = args if args else sorted(self.instruments.keys())
        for name in targets:
            inst = self.instruments.get(name)
            if inst is None:
                self.console.print(f'[red]Unknown instrument: {name}[/]')
                continue
            tunes = inst.get_tune_names()
            color = INSTRUMENT_COLORS.get(name, 'white')
            self.console.print(f'\n[bold {color}]{name.upper()}[/] ({len(tunes)} tunes):')
            for t in tunes:
                self.console.print(f'  • {t}')

    def _cmd_play(self, args: list[str]) -> None:
        if '--all' in args:
            # Activate all tracks with their default tunes
            for tid, track in self.engine.tracks.items():
                track.is_active = True
            self._status_msg = f'Orchestra playing ...'
            self.console.print('[green]Playing orchestra ...[/]')
            self.engine.play_all(self.instruments, blocking=False)
        else:
            if len(args) < 2:
                self.console.print('[yellow]Usage: play <instrument> <tune>[/]')
                return
            name, tune = args[0], args[1]
            inst = self.instruments.get(name)
            if inst is None:
                self.console.print(f'[red]Unknown instrument: {name}[/]')
                return
            # Find or create track for this instrument
            tid = f'{name}_1'
            if tid not in self.engine.tracks:
                tid = self._add_track(name, tune)
            else:
                track = self.engine.tracks[tid]
                # Rebuild with new tune
                track2 = inst.build_track(tune, bpm=track.bpm, track_id=tid)
                track2.volume = track.volume
                track2.pan = track.pan
                track2.reverb = track.reverb
                track2.is_active = True
                track2.label = track.label
                self.engine.tracks[tid] = track2
            self.engine.set_active(tid, True)
            self._status_msg = f'Playing [{name}] {tune} ...'
            self.console.print(f'[green]Playing [[{INSTRUMENT_COLORS.get(name,"white")}]{name}[/]] {tune} ...[/]')
            self.engine.play_track(tid, inst, blocking=False)

    def _cmd_toggle(self, args: list[str]) -> None:
        if not args:
            self.console.print('[yellow]Usage: toggle <track_id>[/]')
            return
        tid = args[0]
        track = self.engine.tracks.get(tid)
        if track is None:
            # Try matching by instrument name (first track)
            tid = f'{args[0]}_1'
            track = self.engine.tracks.get(tid)
        if track is None:
            self.console.print(f'[red]Track {args[0]!r} not found.[/]')
            return
        track.is_active = not track.is_active
        state = '[green]ON[/]' if track.is_active else '[red]OFF[/]'
        self._status_msg = f'{tid} is now {("ON" if track.is_active else "OFF")}'
        self.console.print(f'{tid} → {state}')

    def _cmd_add(self, args: list[str]) -> None:
        if not args:
            self.console.print('[yellow]Usage: add <instrument> [tune][/]')
            return
        name = args[0]
        tune = args[1] if len(args) > 1 else None
        inst = self.instruments.get(name)
        if inst is None:
            self.console.print(f'[red]Unknown instrument: {name}[/]')
            return
        if tune is None:
            tune = inst.get_tune_names()[0]
        tid = self._add_track(name, tune, active=True)
        self._status_msg = f'Added {tid}'
        self.console.print(f'[green]Added track: {tid}[/]')

    def _cmd_remove(self, args: list[str]) -> None:
        if not args:
            self.console.print('[yellow]Usage: remove <track_id>[/]')
            return
        tid = args[0]
        self.engine.remove_track(tid)
        self._status_msg = f'Removed {tid}'
        self.console.print(f'[dim]Removed: {tid}[/]')

    def _cmd_set(self, args: list[str], param: str) -> None:
        if len(args) < 2:
            self.console.print(f'[yellow]Usage: {param} <track_id> <value>[/]')
            return
        tid = args[0]
        # Try shorthand: instrument name -> instrument_1
        if tid not in self.engine.tracks:
            tid = f'{args[0]}_1'
        try:
            val = float(args[1])
        except ValueError:
            self.console.print(f'[red]Invalid value: {args[1]}[/]')
            return

        if param == 'volume':
            self.engine.set_volume(tid, val / 100.0)
        elif param == 'pan':
            self.engine.set_pan(tid, val / 100.0)
        elif param == 'reverb':
            self.engine.set_reverb(tid, val / 100.0)
        elif param == 'bpm':
            self.engine.set_bpm(tid, val)
        elif param == 'transpose':
            self.engine.set_transpose(tid, int(val))

        self._status_msg = f'{tid} {param} = {val}'
        self.console.print(f'[dim]{tid}[/] {param} → [bold]{val}[/]')

    def _cmd_notes(self, args: list[str]) -> None:
        if len(args) < 2:
            self.console.print('[yellow]Usage: notes <instrument> <note sequence>[/]')
            return
        name = args[0]
        note_text = ' '.join(args[1:])
        inst = self.instruments.get(name)
        if inst is None:
            self.console.print(f'[red]Unknown instrument: {name}[/]')
            return
        from core.note_formats import parse_note_sequence, Track
        try:
            notes = parse_note_sequence(note_text)
        except ValueError as e:
            self.console.print(f'[red]Parse error:[/] {e}')
            return
        track = Track(track_id=f'{name}_custom', instrument_type=name, notes=notes, bpm=120.0)
        self.engine.tracks[track.track_id] = track
        self._status_msg = f'Playing notes on {name} ...'
        self.console.print(f'[green]Playing notes on {name}:[/] {note_text}')
        self.engine.play_track(f'{name}_custom', inst, blocking=False)

    def _cmd_synth(self, args: list[str]) -> None:
        from synthesis.song_builder import build_from_chords, build_from_tab
        arg_str = ' '.join(args)

        if '--chords' in args:
            idx = args.index('--chords')
            chord_text = args[idx + 1] if idx + 1 < len(args) else ''
            tracks = build_from_chords(chord_text, bpm=120.0, instrument='piano')
            label = f'chords: {chord_text}'
        elif '--tab' in args:
            idx = args.index('--tab')
            tab_text = args[idx + 1] if idx + 1 < len(args) else ''
            tracks = build_from_tab(tab_text, bpm=120.0)
            label = f'tab: {tab_text[:30]}'
        else:
            self.console.print('[yellow]Usage: synth --chords "Am G C F" OR synth --tab "...[/]"')
            return

        for track in tracks.values():
            self.engine.tracks[track.track_id] = track

        self._status_msg = f'Synthesizing {label}'
        self.console.print(f'[green]Synthesizing: {label}[/]')
        self.engine.play_all(self.instruments, blocking=False)

    def _cmd_export(self, args: list[str]) -> None:
        if len(args) < 2:
            self.console.print('[yellow]Usage: export <track_id> <output.wav>[/]')
            return
        tid = args[0]
        path = args[1]
        track = self.engine.tracks.get(tid)
        if track is None:
            self.console.print(f'[red]Track {tid} not found.[/]')
            return
        inst = self.instruments.get(track.instrument_type)
        if inst is None:
            self.console.print(f'[red]No instrument loaded for {track.instrument_type}[/]')
            return
        out = self.engine.export_track_wav(tid, inst, path=path)
        self.console.print(f'[green]Exported:[/] {out}')

    # ------------------------------------------------------------------
    # Completer
    # ------------------------------------------------------------------

    def _make_completer(self) -> WordCompleter:
        verbs = ['play', 'stop', 'toggle', 'add', 'remove', 'volume', 'pan',
                 'reverb', 'bpm', 'transpose', 'notes', 'synth', 'export',
                 'list', 'tracks', 'help', 'quit', '--all', '--chords', '--tab']
        instrument_names = list(self.instruments.keys())
        track_ids = list(self.engine.tracks.keys())
        all_tunes = []
        for inst in self.instruments.values():
            all_tunes.extend(inst.get_tune_names())
        return WordCompleter(
            verbs + instrument_names + track_ids + all_tunes,
            ignore_case=True,
        )

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    def run(self) -> None:
        """Start the interactive terminal UI."""
        self.console.print(BANNER, style='bold cyan')
        self._print_layout()

        pt_style = Style.from_dict({'prompt': 'bold cyan'})
        session = PromptSession(
            completer=self._make_completer(),
            style=pt_style,
            complete_while_typing=True,
        )

        while True:
            try:
                cmd = session.prompt('orchestra> ')
            except KeyboardInterrupt:
                self.console.print('\n[yellow]Use "quit" to exit.[/]')
                continue
            except EOFError:
                break

            cmd = cmd.strip()
            if not cmd:
                continue

            try:
                self.handle(cmd)
            except SystemExit:
                self.console.print('[dim]Goodbye.[/]')
                break
