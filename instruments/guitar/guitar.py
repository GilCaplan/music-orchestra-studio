"""
instruments/guitar/guitar.py
Guitar instrument — Karplus-Strong plucked string synthesis.

Standalone demo: python instruments/guitar/guitar.py [tune_name] [bpm]
"""

from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import numpy as np
from core.note_formats import NoteEvent, Track
from core.synthesizer import synth_guitar
from instruments.base_instrument import BaseInstrument


class Guitar(BaseInstrument):
    name = 'guitar'
    natural_volume = 0.82

    def __init__(self, volume: float | None = None, transpose: int = 0,
                 damping: float = 0.996):
        super().__init__(volume, transpose)
        self.damping = damping

    def render_note(self, note: NoteEvent, track: Track) -> np.ndarray:
        if note.is_rest:
            return self.render_silence(track.note_duration_seconds(note))
        return synth_guitar(note.pitch_hz, track.note_duration_seconds(note),
                            note.velocity, self.sample_rate, self.damping)

    def get_tunes(self) -> dict[str, list[tuple]]:
        from instruments.guitar.tunes import GUITAR_TUNES
        return GUITAR_TUNES


if __name__ == '__main__':
    tune = sys.argv[1] if len(sys.argv) > 1 else 'greensleeves'
    bpm  = float(sys.argv[2]) if len(sys.argv) > 2 else 100.0
    inst = Guitar()
    if tune == 'list':
        print('Available guitar tunes:', ', '.join(inst.get_tune_names()))
    else:
        inst.play(tune, bpm=bpm)
