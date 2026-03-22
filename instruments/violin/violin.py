"""
instruments/violin/violin.py
Violin instrument — sawtooth harmonics + vibrato.

Standalone demo: python instruments/violin/violin.py [tune_name] [bpm]
"""

from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import numpy as np
from core.note_formats import NoteEvent, Track
from core.synthesizer import synth_violin
from instruments.base_instrument import BaseInstrument


class Violin(BaseInstrument):
    name = 'violin'
    natural_volume = 0.75

    def render_note(self, note: NoteEvent, track: Track) -> np.ndarray:
        if note.is_rest:
            return self.render_silence(track.note_duration_seconds(note))
        return synth_violin(note.pitch_hz, track.note_duration_seconds(note),
                            note.velocity, self.sample_rate)

    def get_tunes(self) -> dict[str, list[tuple]]:
        from instruments.violin.tunes import VIOLIN_TUNES
        return VIOLIN_TUNES


if __name__ == '__main__':
    tune = sys.argv[1] if len(sys.argv) > 1 else 'canon_in_d'
    bpm  = float(sys.argv[2]) if len(sys.argv) > 2 else 72.0
    inst = Violin()
    if tune == 'list':
        print('Available violin tunes:', ', '.join(inst.get_tune_names()))
    else:
        inst.play(tune, bpm=bpm)
