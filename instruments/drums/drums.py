"""
instruments/drums/drums.py
Drum instrument — GM-mapped percussion synthesis.

Drum hits are encoded as MIDI note numbers in pitch_hz:
  36=kick, 38=snare, 42=hihat, 46=openhat, 37=rim,
  49=crash, 50=tom_hi, 47=tom_mid, 45=tom_low

Standalone demo: python instruments/drums/drums.py [pattern_name] [bpm]
"""

from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import numpy as np
from core.note_formats import NoteEvent, Track, hz_to_midi
from core.synthesizer import (synth_kick, synth_snare, synth_hihat,
                               synth_crash, synth_rimshot, synth_tom)
from instruments.base_instrument import BaseInstrument


class Drums(BaseInstrument):
    name = 'drums'
    natural_volume = 0.85

    def render_note(self, note: NoteEvent, track: Track) -> np.ndarray:
        dur = track.note_duration_seconds(note)
        if note.is_rest:
            return self.render_silence(dur)
        midi = round(hz_to_midi(note.pitch_hz))
        vel  = note.velocity
        if   midi == 36: return synth_kick   (min(dur, 0.55), vel)
        elif midi == 38: return synth_snare  (min(dur, 0.25), vel)
        elif midi == 42: return synth_hihat  (min(dur, 0.10), vel, open_hat=False)
        elif midi == 46: return synth_hihat  (min(dur, 0.50), vel, open_hat=True)
        elif midi == 37: return synth_rimshot(min(dur, 0.18), vel)
        elif midi == 49: return synth_crash  (min(dur, 1.20), vel)
        elif midi == 50: return synth_tom    (200.0, min(dur, 0.35), vel)
        elif midi == 47: return synth_tom    (130.0, min(dur, 0.40), vel)
        elif midi == 45: return synth_tom    (90.0,  min(dur, 0.45), vel)
        else:            return self.render_silence(dur)

    def get_tunes(self) -> dict[str, list[tuple]]:
        from instruments.drums.patterns import DRUM_PATTERNS
        return DRUM_PATTERNS

    def build_track(self, tune_name: str, bpm: float = 120.0,
                    track_id: str | None = None) -> Track:
        """Override to handle the special start_beat positioning of drum patterns."""
        from instruments.drums.patterns import DRUM_PATTERNS, build_drum_pattern
        from core.note_formats import NoteEvent, Track, midi_to_hz, parse_note
        from dataclasses import replace

        if tune_name not in DRUM_PATTERNS:
            available = ', '.join(DRUM_PATTERNS.keys())
            raise ValueError(f'Pattern {tune_name!r} not found. Available: {available}')

        raw = build_drum_pattern(tune_name, bars=2)
        tid = track_id or f'{self.name}_1'

        # raw is [(midi_str, duration, velocity), ...]
        # We need to reconstruct start_beat from the beat positions stored in patterns
        from instruments.drums.patterns import build_drum_pattern as _bdp
        all_events_with_pos = []
        from instruments.drums.patterns import (
            _ROCK, _JAZZ, _WALTZ, _MARCH, _BOSSA_NOVA, _REGGAE, _FUNK,
            _SINGLE_STROKE, _PARADIDDLE, _drum_note_str
        )
        pattern_map = {
            'rock': _ROCK, 'jazz': _JAZZ, 'waltz': _WALTZ,
            'march': _MARCH, 'bossa_nova': _BOSSA_NOVA,
            'reggae': _REGGAE, 'funk': _FUNK,
            'single_stroke': _SINGLE_STROKE, 'paradiddle': _PARADIDDLE,
        }
        beats_per_bar = 3 if tune_name == 'waltz' else 4
        sched = pattern_map.get(tune_name, _ROCK)
        bars = 2

        all_beats = []
        for bar in range(bars):
            offset = bar * beats_per_bar
            for midi_note, positions in sched.items():
                for pos in positions:
                    all_beats.append((midi_note, pos + offset))
        all_beats.sort(key=lambda x: x[1])

        notes = []
        for i, (midi_note, beat) in enumerate(all_beats):
            next_beat = all_beats[i+1][1] if i+1 < len(all_beats) else bars*beats_per_bar
            dur = max(0.125, next_beat - beat)
            hz = midi_to_hz(midi_note)
            notes.append(NoteEvent(
                pitch_hz=hz, duration_beats=dur, velocity=0.85,
                start_beat=beat, is_rest=False,
                raw_input=str(midi_note),
            ))

        return Track(
            track_id=tid, instrument_type=self.name,
            notes=notes, bpm=bpm, volume=self.volume,
        )


if __name__ == '__main__':
    pattern = sys.argv[1] if len(sys.argv) > 1 else 'rock'
    bpm     = float(sys.argv[2]) if len(sys.argv) > 2 else 120.0
    inst = Drums()
    if pattern == 'list':
        print('Available drum patterns:', ', '.join(inst.get_tune_names()))
    else:
        inst.play(pattern, bpm=bpm)
