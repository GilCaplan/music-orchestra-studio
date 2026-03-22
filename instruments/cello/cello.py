"""
instruments/cello/cello.py
Cello instrument — deeper bowed string synthesis.

Standalone demo: python instruments/cello/cello.py [tune_name] [bpm]
"""

from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import numpy as np
from core.note_formats import NoteEvent, Track
from core.synthesizer import synth_cello
from instruments.base_instrument import BaseInstrument


class Cello(BaseInstrument):
    name = 'cello'
    natural_volume = 0.78

    def render_note(self, note: NoteEvent, track: Track) -> np.ndarray:
        if note.is_rest:
            return self.render_silence(track.note_duration_seconds(note))
        return synth_cello(note.pitch_hz, track.note_duration_seconds(note),
                           note.velocity, self.sample_rate)

    def get_tunes(self) -> dict[str, list[tuple]]:
        from instruments.cello.tunes import CELLO_TUNES
        return CELLO_TUNES


if __name__ == '__main__':
    tune = sys.argv[1] if len(sys.argv) > 1 else 'bach_cello_suite_1'
    bpm  = float(sys.argv[2]) if len(sys.argv) > 2 else 80.0
    inst = Cello()
    if tune == 'list':
        print('Available cello tunes:', ', '.join(inst.get_tune_names()))
    else:
        inst.play(tune, bpm=bpm)
