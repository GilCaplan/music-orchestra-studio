"""
instruments/base_instrument.py
Abstract base class for all instruments.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
import inspect
import json
import os
import numpy as np
from core.note_formats import NoteEvent, Track, build_sequential_track
from core.synthesizer import SAMPLE_RATE


class BaseInstrument(ABC):
    """Abstract base for all instrument implementations."""

    name: str = 'unknown'     # class-level identifier
    sample_rate: int = SAMPLE_RATE

    # Default per-instrument natural volume (relative loudness in an orchestra)
    natural_volume: float = 0.8

    def __init__(self, volume: float | None = None, transpose: int = 0):
        self.volume = volume if volume is not None else self.natural_volume
        self.transpose_semitones = transpose

    @abstractmethod
    def render_note(self, note: NoteEvent, track: Track) -> np.ndarray:
        """Render a single NoteEvent to audio samples (float32, mono).

        Returns: np.ndarray shape (N,) float32, values in [-1, 1].
        N = int(note_duration_seconds * sample_rate).
        Must return correct-length silence for rests.
        Do NOT apply track.volume — that happens during orchestra mix.
        """

    @abstractmethod
    def get_tunes(self) -> dict[str, list[tuple]]:
        """Return dict of tune_name -> list of (note_str, duration_beats[, velocity]) tuples."""

    def render_silence(self, duration_s: float) -> np.ndarray:
        return np.zeros(max(1, int(duration_s * self.sample_rate)), dtype=np.float32)

    # ------------------------------------------------------------------
    # User tune persistence
    # ------------------------------------------------------------------

    def _user_tunes_path(self) -> str:
        """Path to the user_tunes.json file for this instrument."""
        inst_dir = os.path.dirname(os.path.abspath(inspect.getfile(type(self))))
        return os.path.join(inst_dir, 'user_tunes.json')

    def load_user_tunes(self) -> dict[str, list[tuple]]:
        """Load saved user tunes from JSON. Returns {name: [(note, dur, vel), ...]}."""
        path = self._user_tunes_path()
        if not os.path.isfile(path):
            return {}
        with open(path) as f:
            raw = json.load(f)
        return {name: [tuple(n) for n in notes] for name, notes in raw.items()}

    def save_user_tune(self, name: str, notes: list[tuple]) -> str:
        """Save a named tune to user_tunes.json. Returns the file path."""
        path = self._user_tunes_path()
        tunes: dict = {}
        if os.path.isfile(path):
            with open(path) as f:
                tunes = json.load(f)
        tunes[name] = [list(n) for n in notes]
        with open(path, 'w') as f:
            json.dump(tunes, f, indent=2)
        return path

    def delete_user_tune(self, name: str) -> bool:
        """Delete a user-saved tune. Returns True if deleted, False if not found."""
        path = self._user_tunes_path()
        if not os.path.isfile(path):
            return False
        with open(path) as f:
            tunes = json.load(f)
        if name not in tunes:
            return False
        del tunes[name]
        with open(path, 'w') as f:
            json.dump(tunes, f, indent=2)
        return True

    def get_all_tunes(self) -> dict[str, list[tuple]]:
        """Built-in tunes merged with user-saved tunes (user tunes take precedence on name clash)."""
        tunes = dict(self.get_tunes())
        tunes.update(self.load_user_tunes())
        return tunes

    def get_tune_names(self) -> list[str]:
        return list(self.get_all_tunes().keys())

    def build_track(self, tune_name: str, bpm: float = 120.0,
                    track_id: str | None = None) -> Track:
        """Build a Track from a preset or user-saved tune name."""
        tunes = self.get_all_tunes()
        if tune_name not in tunes:
            available = ', '.join(tunes.keys())
            raise ValueError(f'Tune {tune_name!r} not found. Available: {available}')
        tid = track_id or f'{self.name}_1'
        return build_sequential_track(
            tunes[tune_name], track_id=tid,  # tunes is get_all_tunes() — includes user tunes
            instrument_type=self.name, bpm=bpm,
            volume=self.volume,
        )

    def play(self, tune_name: str, bpm: float = 120.0) -> None:
        """Synthesize and play a preset tune (standalone playback)."""
        import sounddevice as sd
        track = self.build_track(tune_name, bpm=bpm)
        audio = self._render_track(track)
        print(f'Playing [{self.name}] {tune_name} at {bpm} BPM ...')
        sd.play(audio, samplerate=self.sample_rate)
        sd.wait()
        print('Done.')

    def _render_track(self, track: Track) -> np.ndarray:
        """Render all notes in a track to a mono float32 array."""
        total_samples = max(1, int(track.total_seconds() * self.sample_rate))
        output = np.zeros(total_samples, dtype=np.float64)
        from core.note_formats import transpose_note
        for note in track.notes:
            note = transpose_note(note, track.transpose_semitones)
            start = int(track.note_start_seconds(note) * self.sample_rate)
            chunk = self.render_note(note, track)
            end = min(start + len(chunk), total_samples)
            length = end - start
            if length > 0:
                output[start:end] += chunk[:length]
        # Normalize
        peak = np.abs(output).max()
        if peak > 1e-10:
            output = output * (0.9 / peak)
        return output.astype(np.float32)
