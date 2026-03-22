"""
instruments/bass/bass.py
Bass guitar — warm Karplus-Strong at low frequencies.

Standalone demo: python instruments/bass/bass.py [tune_name] [bpm]
"""

from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import numpy as np
from core.note_formats import NoteEvent, Track
from core.synthesizer import synth_bass
from instruments.base_instrument import BaseInstrument


class Bass(BaseInstrument):
    name = 'bass'
    natural_volume = 0.90

    def render_note(self, note: NoteEvent, track: Track) -> np.ndarray:
        if note.is_rest:
            return self.render_silence(track.note_duration_seconds(note))
        return synth_bass(note.pitch_hz, track.note_duration_seconds(note),
                          note.velocity, self.sample_rate)

    def get_tunes(self) -> dict[str, list[tuple]]:
        from instruments.bass.tunes import BASS_TUNES
        return BASS_TUNES


if __name__ == '__main__':
    tune = sys.argv[1] if len(sys.argv) > 1 else 'stand_by_me'
    bpm  = float(sys.argv[2]) if len(sys.argv) > 2 else 120.0
    inst = Bass()
    if tune == 'list':
        print('Available bass tunes:', ', '.join(inst.get_tune_names()))
    else:
        inst.play(tune, bpm=bpm)
