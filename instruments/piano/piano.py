"""
instruments/piano/piano.py
Piano instrument — additive synthesis with harmonic decay.

Standalone demo: python instruments/piano/piano.py [tune_name] [bpm]
"""

from __future__ import annotations
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import numpy as np
from core.note_formats import NoteEvent, Track
from core.synthesizer import synth_piano, SAMPLE_RATE
from instruments.base_instrument import BaseInstrument


class Piano(BaseInstrument):
    name = 'piano'
    natural_volume = 0.85

    def __init__(self, volume: float | None = None, transpose: int = 0):
        super().__init__(volume, transpose)

    def render_note(self, note: NoteEvent, track: Track) -> np.ndarray:
        if note.is_rest:
            return self.render_silence(track.note_duration_seconds(note))
        return synth_piano(note.pitch_hz, track.note_duration_seconds(note),
                           note.velocity, self.sample_rate)

    def get_tunes(self) -> dict[str, list[tuple]]:
        from instruments.piano.tunes import PIANO_TUNES
        return PIANO_TUNES


if __name__ == '__main__':
    tune = sys.argv[1] if len(sys.argv) > 1 else 'fur_elise'
    bpm  = float(sys.argv[2]) if len(sys.argv) > 2 else 138.0
    piano = Piano()
    if tune == 'list':
        print('Available piano tunes:', ', '.join(piano.get_tune_names()))
    else:
        piano.play(tune, bpm=bpm)
