"""
instruments/flute/flute.py
Flute instrument — pure sine + breathy noise.

Standalone demo: python instruments/flute/flute.py [tune_name] [bpm]
"""

from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import numpy as np
from core.note_formats import NoteEvent, Track
from core.synthesizer import synth_flute
from instruments.base_instrument import BaseInstrument


class Flute(BaseInstrument):
    name = 'flute'
    natural_volume = 0.65

    def render_note(self, note: NoteEvent, track: Track) -> np.ndarray:
        if note.is_rest:
            return self.render_silence(track.note_duration_seconds(note))
        return synth_flute(note.pitch_hz, track.note_duration_seconds(note),
                           note.velocity, self.sample_rate)

    def get_tunes(self) -> dict[str, list[tuple]]:
        from instruments.flute.tunes import FLUTE_TUNES
        return FLUTE_TUNES


if __name__ == '__main__':
    tune = sys.argv[1] if len(sys.argv) > 1 else 'jesu_joy'
    bpm  = float(sys.argv[2]) if len(sys.argv) > 2 else 100.0
    inst = Flute()
    if tune == 'list':
        print('Available flute tunes:', ', '.join(inst.get_tune_names()))
    else:
        inst.play(tune, bpm=bpm)
