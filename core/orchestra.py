"""
core/orchestra.py
Orchestra engine — render, mix (stereo, pan, reverb), and play multiple tracks.
"""

from __future__ import annotations
import threading
import wave
import struct
import os
import tempfile
import numpy as np
from core.note_formats import NoteEvent, Track, transpose_note
from core.synthesizer import apply_reverb, SAMPLE_RATE


class OrchestraEngine:
    """Coordinates multiple tracks, renders to stereo audio, manages playback."""

    MAX_HISTORY = 20

    def __init__(self, sample_rate: int = SAMPLE_RATE):
        self.sample_rate = sample_rate
        self.tracks: dict[str, Track] = {}
        self._playback_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        # Undo/redo: per-track note snapshot stacks
        self._undo_stack: dict[str, list[list[NoteEvent]]] = {}
        self._redo_stack: dict[str, list[list[NoteEvent]]] = {}

    # ------------------------------------------------------------------
    # Undo / Redo
    # ------------------------------------------------------------------

    def push_history(self, track_id: str) -> None:
        """Snapshot current notes for a track before a mutation."""
        track = self.tracks.get(track_id)
        if track is None:
            return
        from dataclasses import replace as _replace
        snapshot = [_replace(n) for n in track.notes]
        stack = self._undo_stack.setdefault(track_id, [])
        stack.append(snapshot)
        if len(stack) > self.MAX_HISTORY:
            stack.pop(0)
        # Clear redo on new mutation
        self._redo_stack.pop(track_id, None)

    def undo(self, track_id: str) -> bool:
        """Restore previous note state. Returns True if successful."""
        stack = self._undo_stack.get(track_id, [])
        track = self.tracks.get(track_id)
        if not stack or track is None:
            return False
        from dataclasses import replace as _replace
        # Save current state to redo
        redo = self._redo_stack.setdefault(track_id, [])
        redo.append([_replace(n) for n in track.notes])
        track.notes = stack.pop()
        return True

    def redo(self, track_id: str) -> bool:
        """Re-apply a reverted change. Returns True if successful."""
        stack = self._redo_stack.get(track_id, [])
        track = self.tracks.get(track_id)
        if not stack or track is None:
            return False
        from dataclasses import replace as _replace
        undo = self._undo_stack.setdefault(track_id, [])
        undo.append([_replace(n) for n in track.notes])
        track.notes = stack.pop()
        return True

    # ------------------------------------------------------------------
    # Track management
    # ------------------------------------------------------------------

    def add_track(self, track: Track) -> None:
        self.tracks[track.track_id] = track

    def remove_track(self, track_id: str) -> None:
        self.tracks.pop(track_id, None)

    def get_track(self, track_id: str) -> Track | None:
        return self.tracks.get(track_id)

    def set_active(self, track_id: str, active: bool) -> None:
        if t := self.tracks.get(track_id):
            t.is_active = active

    def set_volume(self, track_id: str, volume: float) -> None:
        if t := self.tracks.get(track_id):
            t.volume = max(0.0, min(1.0, volume))

    def set_pan(self, track_id: str, pan: float) -> None:
        if t := self.tracks.get(track_id):
            t.pan = max(-1.0, min(1.0, pan))

    def set_reverb(self, track_id: str, reverb: float) -> None:
        if t := self.tracks.get(track_id):
            t.reverb = max(0.0, min(1.0, reverb))

    def set_bpm(self, track_id: str, bpm: float) -> None:
        if t := self.tracks.get(track_id):
            t.bpm = max(20.0, min(300.0, bpm))

    def set_transpose(self, track_id: str, semitones: int) -> None:
        if t := self.tracks.get(track_id):
            t.transpose_semitones = semitones

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def render_track(self, track: Track, instrument) -> np.ndarray:
        """Render a single Track to a mono float32 array using the given instrument."""
        from dataclasses import replace as _replace
        # Velocity = speed multiplier: velocity=2 → note plays 2× faster (half the duration).
        # Compute effective total duration accounting for velocity-scaled note lengths.
        if track.notes:
            max_end = max(
                n.start_beat + (n.duration_beats / max(0.05, n.velocity))
                for n in track.notes
            )
            effective_secs = (max_end / max(1.0, track.bpm)) * 60.0
        else:
            effective_secs = 0.0
        # Add 2.0 s of padding so ADSR release and reverb tails decay naturally.
        total_samples = max(1, int((effective_secs + 2.0) * self.sample_rate))
        output = np.zeros(total_samples, dtype=np.float64)

        for note in track.notes:
            note = transpose_note(note, track.transpose_semitones)
            # Apply velocity as a speed multiplier — scale the rendered duration.
            if abs(note.velocity - 1.0) > 0.005:
                scaled_dur = note.duration_beats / max(0.05, note.velocity)
                note = _replace(note, duration_beats=max(0.01, scaled_dur))
            start = int(track.note_start_seconds(note) * self.sample_rate)
            chunk = instrument.render_note(note, track).astype(np.float64)
            # Apply per-note volume (loudness gain)
            note_vol = getattr(note, 'volume', 1.0)
            if abs(note_vol - 1.0) > 0.005:
                chunk = chunk * max(0.0, note_vol)
            end = min(start + len(chunk), total_samples)
            length = end - start
            if length > 0:
                output[start:end] += chunk[:length]

        # Apply reverb (mono)
        mono = output.astype(np.float32)
        if track.reverb > 0.01:
            mono = apply_reverb(mono, track.reverb, self.sample_rate)

        # Normalize mono track individually
        peak = np.abs(mono).max()
        if peak > 1e-10:
            mono = (mono * (0.95 / peak)).astype(np.float32)

        return mono

    def _mono_to_stereo(self, mono: np.ndarray, pan: float) -> np.ndarray:
        """Pan a mono signal to stereo. pan: -1=left, 0=center, 1=right."""
        pan = max(-1.0, min(1.0, pan))
        left_gain  = np.sqrt(max(0.0, (1.0 - pan) / 2.0))
        right_gain = np.sqrt(max(0.0, (1.0 + pan) / 2.0))
        stereo = np.column_stack([mono * left_gain, mono * right_gain])
        return stereo.astype(np.float32)

    def mix_tracks(
        self,
        rendered: dict[str, np.ndarray],
    ) -> np.ndarray:
        """Mix rendered mono tracks into a normalized stereo float32 array.

        Returns: shape (N, 2) float32 in [-0.95, 0.95].
        """
        if not rendered:
            return np.zeros((1, 2), dtype=np.float32)

        max_len = max(len(a) for a in rendered.values())
        buf = np.zeros((max_len, 2), dtype=np.float64)

        for track_id, audio in rendered.items():
            track = self.tracks.get(track_id)
            if track is None or not track.is_active:
                continue
            stereo = self._mono_to_stereo(audio, track.pan)
            padded = np.zeros((max_len, 2), dtype=np.float64)
            padded[:len(stereo)] = stereo
            buf += padded * track.volume

        # Peak normalize with headroom
        peak = np.abs(buf).max()
        if peak > 1e-10:
            buf = buf * (0.92 / peak)

        return buf.astype(np.float32)

    def render_orchestra(self, instruments: dict[str, object]) -> np.ndarray:
        """Render all active tracks and mix to stereo. Returns (N, 2) float32."""
        rendered: dict[str, np.ndarray] = {}
        for track_id, track in self.tracks.items():
            if not track.is_active:
                continue
            inst = instruments.get(track.instrument_type)
            if inst is None:
                continue
            rendered[track_id] = self.render_track(track, inst)
        return self.mix_tracks(rendered)

    def render_solo(self, track_id: str, instrument) -> np.ndarray:
        """Render a single track to stereo (solo mode)."""
        track = self.tracks.get(track_id)
        if track is None:
            return np.zeros((1, 2), dtype=np.float32)
        mono = self.render_track(track, instrument)
        stereo = self._mono_to_stereo(mono, track.pan)
        peak = np.abs(stereo).max()
        if peak > 1e-10:
            stereo = (stereo * (0.92 / peak)).astype(np.float32)
        return stereo

    # ------------------------------------------------------------------
    # Playback
    # ------------------------------------------------------------------

    def play_array(self, audio: np.ndarray, blocking: bool = True) -> None:
        """Play a (N, 2) or (N,) float32 array via sounddevice."""
        import sounddevice as sd
        self._stop_event.clear()
        sd.stop()
        if blocking:
            sd.play(audio, samplerate=self.sample_rate)
            sd.wait()
        else:
            def _play():
                sd.play(audio, samplerate=self.sample_rate)
                sd.wait()
                self._stop_event.set()
            self._playback_thread = threading.Thread(target=_play, daemon=True)
            self._playback_thread.start()

    def stop(self) -> None:
        import sounddevice as sd
        sd.stop()
        self._stop_event.set()
        if self._playback_thread:
            self._playback_thread.join(timeout=1.0)

    def is_playing(self) -> bool:
        return (self._playback_thread is not None
                and self._playback_thread.is_alive()
                and not self._stop_event.is_set())

    def play_track(self, track_id: str, instrument, blocking: bool = True) -> None:
        """Solo-play a single track."""
        audio = self.render_solo(track_id, instrument)
        self.play_array(audio, blocking=blocking)

    def play_all(self, instruments: dict[str, object], blocking: bool = True) -> None:
        """Render and play all active tracks as orchestra."""
        audio = self.render_orchestra(instruments)
        self.play_array(audio, blocking=blocking)

    # ------------------------------------------------------------------
    # WAV export
    # ------------------------------------------------------------------

    def export_wav(self, audio: np.ndarray, path: str) -> str:
        """Export a stereo or mono float32 array to a WAV file. Returns path."""
        if audio.ndim == 1:
            audio = np.column_stack([audio, audio])

        # Convert float32 [-1,1] to int16
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
        n_samples, n_channels = pcm.shape

        with wave.open(path, 'wb') as wf:
            wf.setnchannels(n_channels)
            wf.setsampwidth(2)  # 16-bit
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm.tobytes())

        return path

    def export_track_wav(self, track_id: str, instrument, path: str | None = None) -> str:
        """Export a single track to WAV. Returns the file path."""
        audio = self.render_solo(track_id, instrument)
        if path is None:
            path = os.path.join(tempfile.gettempdir(), f'{track_id}.wav')
        return self.export_wav(audio, path)

    def export_orchestra_wav(self, instruments: dict[str, object],
                              path: str | None = None) -> str:
        """Export the full orchestra mix to WAV. Returns the file path."""
        audio = self.render_orchestra(instruments)
        if path is None:
            path = os.path.join(tempfile.gettempdir(), 'orchestra.wav')
        return self.export_wav(audio, path)
