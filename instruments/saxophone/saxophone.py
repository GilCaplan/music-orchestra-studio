"""
instruments/saxophone/saxophone.py
Saxophone instrument — reed-like sawtooth synthesis.

Standalone demo: python instruments/saxophone/saxophone.py [tune_name] [bpm]
"""

from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import numpy as np
from core.note_formats import NoteEvent, Track
from core.synthesizer import synth_saxophone
from instruments.base_instrument import BaseInstrument


class Saxophone(BaseInstrument):
    name = 'saxophone'
    natural_volume = 0.80

    def render_note(self, note: NoteEvent, track: Track) -> np.ndarray:
        if note.is_rest:
            return self.render_silence(track.note_duration_seconds(note))
        return synth_saxophone(note.pitch_hz, track.note_duration_seconds(note),
                               note.velocity, self.sample_rate)

    def get_tunes(self) -> dict[str, list[tuple]]:
        from instruments.saxophone.tunes import SAXOPHONE_TUNES
        return SAXOPHONE_TUNES


if __name__ == '__main__':
    tune = sys.argv[1] if len(sys.argv) > 1 else 'take_five'
    bpm  = float(sys.argv[2]) if len(sys.argv) > 2 else 176.0
    inst = Saxophone()
    if tune == 'list':
        print('Available saxophone tunes:', ', '.join(inst.get_tune_names()))
    else:
        inst.play(tune, bpm=bpm)
