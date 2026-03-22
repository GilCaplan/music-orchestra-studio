"""
core/synthesizer.py
Audio synthesis engine — all waveform generation.

Every synth function returns np.ndarray shape (N,) float32 in [-1.0, 1.0].
N = int(duration_seconds * SAMPLE_RATE)
"""

from __future__ import annotations
import numpy as np
from scipy.signal import fftconvolve

SAMPLE_RATE: int = 44100


# ---------------------------------------------------------------------------
# Envelope helpers
# ---------------------------------------------------------------------------

def make_adsr(n: int, attack_s: float, decay_s: float,
              sustain: float, release_s: float, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Build an ADSR envelope of length n samples."""
    a = int(attack_s * sr)
    d = int(decay_s * sr)
    r = int(release_s * sr)
    s_len = max(0, n - a - d - r)
    env = np.zeros(n, dtype=np.float64)
    # attack: linear 0 -> 1
    if a > 0:
        env[:a] = np.linspace(0, 1, a, endpoint=False)
    # decay: 1 -> sustain (exponential feel via linspace + sqrt)
    end_d = min(a + d, n)
    if d > 0 and end_d > a:
        t = np.linspace(0, 1, end_d - a)
        env[a:end_d] = 1.0 - (1.0 - sustain) * t
    # sustain flat
    s_start = a + d
    s_end = s_start + s_len
    if s_len > 0:
        env[s_start:s_end] = sustain
    # release: sustain -> 0 (linear)
    r_start = s_end
    r_end = min(r_start + r, n)
    r_actual = r_end - r_start
    if r_actual > 0:
        env[r_start:r_end] = np.linspace(sustain, 0, r_actual)
    return env


def _normalize(wave: np.ndarray, headroom: float = 0.9) -> np.ndarray:
    peak = np.abs(wave).max()
    if peak < 1e-10:
        return wave
    return (wave * (headroom / peak)).astype(np.float32)


# ---------------------------------------------------------------------------
# Piano — additive synthesis with harmonic decay
# ---------------------------------------------------------------------------

PIANO_HARMONIC_AMPS = [1.0, 0.50, 0.25, 0.125, 0.063, 0.031, 0.016, 0.008]


def synth_piano(freq: float, duration: float, velocity: float = 0.8,
                sr: int = SAMPLE_RATE) -> np.ndarray:
    """Additive piano synthesis with 8 harmonics and per-harmonic decay."""
    n = int(duration * sr)
    if n <= 0:
        return np.zeros(1, dtype=np.float32)
    t = np.linspace(0, duration, n, endpoint=False)
    wave = np.zeros(n, dtype=np.float64)
    # Harmonic decay should be independent of note length (real strings decay at a fixed rate)
    for h, amp in enumerate(PIANO_HARMONIC_AMPS, start=1):
        decay = np.exp(-t * (1.0 + h * 0.25))
        wave += amp * np.sin(2 * np.pi * freq * h * t) * decay

    # Piano strings continue vibrating naturally. The ADSR release simulates the damper coming down.
    env = make_adsr(n, attack_s=0.005, decay_s=0.0, sustain=1.0, 
                    release_s=min(0.12, duration * 0.2), sr=sr)
    wave = wave * env * velocity
    return _normalize(wave)


# ---------------------------------------------------------------------------
# Guitar — Karplus-Strong plucked string
# ---------------------------------------------------------------------------

def synth_guitar(freq: float, duration: float, velocity: float = 0.8,
                 sr: int = SAMPLE_RATE, damping: float = 0.996) -> np.ndarray:
    """Karplus-Strong plucked string synthesis."""
    buf_len = max(2, round(sr / freq))
    n_samples = int(duration * sr)
    buf = np.random.uniform(-velocity, velocity, buf_len).astype(np.float64)
    output = np.empty(n_samples, dtype=np.float64)
    for i in range(n_samples):
        output[i] = buf[i % buf_len]
        avg = damping * 0.5 * (buf[i % buf_len] + buf[(i + 1) % buf_len])
        buf[i % buf_len] = avg
    return _normalize(output)


# ---------------------------------------------------------------------------
# Bass — Karplus-Strong, warmer (higher damping, lower initial noise)
# ---------------------------------------------------------------------------

def synth_bass(freq: float, duration: float, velocity: float = 0.8,
               sr: int = SAMPLE_RATE) -> np.ndarray:
    """Warm bass synthesis via Karplus-Strong with higher damping."""
    return synth_guitar(freq, duration, velocity, sr, damping=0.998)


# ---------------------------------------------------------------------------
# Violin — sawtooth harmonics + vibrato
# ---------------------------------------------------------------------------

def synth_violin(freq: float, duration: float, velocity: float = 0.8,
                 sr: int = SAMPLE_RATE, vibrato_rate: float = 5.5,
                 vibrato_depth: float = 0.0028) -> np.ndarray:
    """Bowed violin — correct vibrato, realistic harmonic profile, bow noise."""
    from scipy.signal import butter, lfilter
    n = int(duration * sr)
    if n <= 0:
        return np.zeros(1, dtype=np.float32)
    t = np.linspace(0, duration, n, endpoint=False)

    # Vibrato fades in after ~120 ms (bow contact delay), then reaches full depth
    vibrato_env = np.clip((t - 0.12) / 0.10, 0.0, 1.0)
    vibrato = 1.0 + vibrato_depth * vibrato_env * np.sin(2 * np.pi * vibrato_rate * t)

    # Single vibrato-modulated fundamental phase; harmonics derive from k * fund_phase
    # This keeps harmonic relationships locked (no per-harmonic wobble divergence)
    fund_phase = np.cumsum(2 * np.pi * freq * vibrato / sr)

    # Violin harmonic amplitudes — stronger 2nd/3rd, measured spectral rolloff
    harmonic_amps = [1.0, 0.72, 0.52, 0.35, 0.22, 0.14, 0.09, 0.05, 0.03, 0.02]
    wave = np.zeros(n, dtype=np.float64)
    for k, amp in enumerate(harmonic_amps, start=1):
        wave += amp * np.sin(k * fund_phase)

    # Subtle bow noise (rosin-string friction) — high-pass filtered white noise
    rng = np.random.default_rng(seed=int(freq))
    noise = rng.standard_normal(n) * 0.018
    b, a = butter(2, 1800.0 / (sr / 2.0), btype='high')
    wave += lfilter(b, a, noise)

    # ADSR: slow bow attack, sustain, short release
    attack_s  = min(0.13, duration * 0.18)
    release_s = min(0.09, duration * 0.15)
    env = make_adsr(n, attack_s=attack_s, decay_s=0.0, sustain=1.0, release_s=release_s, sr=sr)
    wave = wave * env * velocity
    return _normalize(wave)


# ---------------------------------------------------------------------------
# Cello — deeper sawtooth, slower vibrato, darker tone
# ---------------------------------------------------------------------------

def synth_cello(freq: float, duration: float, velocity: float = 0.8,
                sr: int = SAMPLE_RATE) -> np.ndarray:
    """Cello: deeper, darker version of bowed string synthesis."""
    n = int(duration * sr)
    if n <= 0:
        return np.zeros(1, dtype=np.float32)
    t = np.linspace(0, duration, n, endpoint=False)
    
    # Delayed vibrato
    vibrato_env = np.clip((t - 0.15) / 0.15, 0.0, 1.0)
    vibrato = 1.0 + 0.003 * vibrato_env * np.sin(2 * np.pi * 4.5 * t)
    fund_phase = np.cumsum(2 * np.pi * freq * vibrato / sr)
    
    wave = np.zeros(n, dtype=np.float64)
    # Cello has stronger low harmonics — more cello-like timbre
    for k in range(1, 10):
        amp = 1.0 / k if k <= 4 else 0.5 / k
        wave += amp * np.sin(k * fund_phase)
        
    # ADSR env instead of raw minimum
    env = make_adsr(n, attack_s=0.12, decay_s=0.0, sustain=1.0, release_s=0.1, sr=sr)
    wave = wave * env * velocity
    return _normalize(wave)


# ---------------------------------------------------------------------------
# Flute — pure sine dominant + breathy noise
# ---------------------------------------------------------------------------

def synth_flute(freq: float, duration: float, velocity: float = 0.8,
                sr: int = SAMPLE_RATE) -> np.ndarray:
    """Flute: pure tone (dominant sine) with gentle breathiness."""
    n = int(duration * sr)
    if n <= 0:
        return np.zeros(1, dtype=np.float32)
    t = np.linspace(0, duration, n, endpoint=False)
    
    vibrato_env = np.clip((t - 0.10) / 0.15, 0.0, 1.0)
    vibrato = 1.0 + 0.003 * vibrato_env * np.sin(2 * np.pi * 4.8 * t)
    fund_phase = np.cumsum(2 * np.pi * freq * vibrato / sr)
    
    # Flute: fundamental dominant, some 2nd/3rd harmonic, tiny breath noise
    wave = np.sin(fund_phase) + 0.15 * np.sin(2 * fund_phase) + 0.05 * np.sin(3 * fund_phase)
    
    # Breathy noise filtered through low-pass
    noise = np.random.uniform(-0.08, 0.08, n)
    noise = np.convolve(noise, np.ones(30) / 30, mode='same')
    wave = wave + noise
    
    # Airy envelope
    env = make_adsr(n, attack_s=0.08, decay_s=0.0, sustain=1.0, release_s=0.06, sr=sr)
    wave = wave * env * velocity
    return _normalize(wave)


# ---------------------------------------------------------------------------
# Saxophone — sawtooth + reed buzz simulation
# ---------------------------------------------------------------------------

def synth_saxophone(freq: float, duration: float, velocity: float = 0.8,
                    sr: int = SAMPLE_RATE) -> np.ndarray:
    """Saxophone: rich sawtooth harmonics with reed-like character."""
    n = int(duration * sr)
    if n <= 0:
        return np.zeros(1, dtype=np.float32)
    t = np.linspace(0, duration, n, endpoint=False)
    
    # Slow vibrato, slightly wider than violin
    vibrato_env = np.clip((t - 0.10) / 0.15, 0.0, 1.0)
    vibrato = 1.0 + 0.005 * vibrato_env * np.sin(2 * np.pi * 5.5 * t)
    fund_phase = np.cumsum(2 * np.pi * freq * vibrato / sr)
    
    wave = np.zeros(n, dtype=np.float64)
    # Saxophone spectrum: odd harmonics slightly stronger (like clarinet) + even present
    amps = [1.0, 0.8, 0.6, 0.5, 0.4, 0.3, 0.2, 0.15, 0.1, 0.08]
    for k, amp in enumerate(amps, start=1):
        wave += amp * np.sin(k * fund_phase)
        
    # Reed buzz: tiny harmonic noise on attack
    reed = np.random.uniform(-0.05, 0.05, n) * np.exp(-15 * t)
    wave += reed
    
    env = make_adsr(n, attack_s=0.03, decay_s=0.05, sustain=0.85,
                    release_s=min(0.15, duration * 0.15), sr=sr)
    wave = wave * env * velocity
    return _normalize(wave)


# ---------------------------------------------------------------------------
# Trumpet — bright square/sawtooth, punchy brass attack
# ---------------------------------------------------------------------------

def synth_trumpet(freq: float, duration: float, velocity: float = 0.8,
                  sr: int = SAMPLE_RATE) -> np.ndarray:
    """Trumpet: bright brass tone with punchy attack and high harmonics."""
    n = int(duration * sr)
    if n <= 0:
        return np.zeros(1, dtype=np.float32)
    t = np.linspace(0, duration, n, endpoint=False)
    
    # Slight vibrato on sustained notes
    vibrato_env = np.clip((t - 0.15) / 0.15, 0.0, 1.0)
    vibrato = 1.0 + 0.004 * vibrato_env * np.sin(2 * np.pi * 6.0 * t)
    fund_phase = np.cumsum(2 * np.pi * freq * vibrato / sr)
    
    wave = np.zeros(n, dtype=np.float64)
    # Trumpet spectrum: strong harmonics 1-8, bright character
    amps = [1.0, 0.9, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2]
    for k, amp in enumerate(amps, start=1):
        wave += amp * np.sin(k * fund_phase)
        
    # Brassy attack transient
    attack_buzz = np.random.uniform(-0.3, 0.3, n) * np.exp(-25 * t) * velocity
    wave += attack_buzz
    
    env = make_adsr(n, attack_s=0.015, decay_s=0.04, sustain=0.88,
                    release_s=min(0.12, duration * 0.12), sr=sr)
    wave = wave * env * velocity
    return _normalize(wave)


# ---------------------------------------------------------------------------
# Drums — individual drum sound synthesis
# ---------------------------------------------------------------------------

def synth_kick(duration: float = 0.5, velocity: float = 0.9,
               sr: int = SAMPLE_RATE) -> np.ndarray:
    """Kick drum: pitch-swept sine burst with fast decay."""
    n = int(duration * sr)
    t = np.linspace(0, duration, n, endpoint=False)
    # Frequency sweep: 150 Hz -> 50 Hz
    f_inst = 150.0 * np.exp(-15.0 * t) + 50.0
    phase = np.cumsum(2 * np.pi * f_inst / sr)
    wave = np.sin(phase) * np.exp(-8.0 * t) * velocity
    return wave.astype(np.float32)


def synth_snare(duration: float = 0.22, velocity: float = 0.9,
                sr: int = SAMPLE_RATE) -> np.ndarray:
    """Snare drum: noise layer + sine body."""
    n = int(duration * sr)
    t = np.linspace(0, duration, n, endpoint=False)
    noise = np.random.uniform(-1, 1, n)
    body = np.sin(2 * np.pi * 200 * t)
    wave = (0.6 * noise + 0.4 * body) * np.exp(-18.0 * t) * velocity
    return wave.astype(np.float32)


def synth_hihat(duration: float = 0.09, velocity: float = 0.8,
                open_hat: bool = False, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Hi-hat: high-pass filtered noise."""
    n = int(duration * sr)
    t = np.linspace(0, duration, n, endpoint=False)
    noise = np.random.uniform(-1, 1, n)
    # Simple high-pass via first difference
    hpf = np.diff(noise, prepend=noise[0])
    decay_rate = 3.0 if open_hat else 12.0
    wave = np.clip(hpf, -1, 1) * np.exp(-decay_rate * t) * velocity
    return wave.astype(np.float32)


def synth_crash(duration: float = 1.2, velocity: float = 0.85,
                sr: int = SAMPLE_RATE) -> np.ndarray:
    """Crash cymbal: colored noise with long decay."""
    n = int(duration * sr)
    t = np.linspace(0, duration, n, endpoint=False)
    noise = np.random.uniform(-1, 1, n)
    hpf = np.diff(noise, prepend=noise[0])
    wave = np.clip(hpf, -1, 1) * np.exp(-3.5 * t) * velocity
    return wave.astype(np.float32)


def synth_rimshot(duration: float = 0.15, velocity: float = 0.85,
                  sr: int = SAMPLE_RATE) -> np.ndarray:
    """Rim shot: high-pitched noise + 400Hz sine, fast decay."""
    n = int(duration * sr)
    t = np.linspace(0, duration, n, endpoint=False)
    noise = np.random.uniform(-1, 1, n)
    rim = np.sin(2 * np.pi * 400 * t)
    wave = (0.5 * noise + 0.5 * rim) * np.exp(-30.0 * t) * velocity
    return wave.astype(np.float32)


def synth_tom(freq: float = 100.0, duration: float = 0.35,
              velocity: float = 0.85, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Tom drum: pitched sine with noise and decay."""
    n = int(duration * sr)
    t = np.linspace(0, duration, n, endpoint=False)
    f_inst = freq * np.exp(-8.0 * t) + (freq * 0.5)
    phase = np.cumsum(2 * np.pi * f_inst / sr)
    noise = np.random.uniform(-0.2, 0.2, n)
    wave = (0.8 * np.sin(phase) + 0.2 * noise) * np.exp(-7.0 * t) * velocity
    return wave.astype(np.float32)


# ---------------------------------------------------------------------------
# Organ — sustained sine harmonics, no decay (drawbar-style)
# ---------------------------------------------------------------------------

def synth_organ(freq: float, duration: float, velocity: float = 0.8,
                sr: int = SAMPLE_RATE) -> np.ndarray:
    """Pipe organ / Hammond-style: sustained additive harmonics."""
    n = int(duration * sr)
    if n <= 0:
        return np.zeros(1, dtype=np.float32)
    t = np.linspace(0, duration, n, endpoint=False)
    # Drawbar-style: harmonics 1, 2, 3, 4, 5, 6, 8
    drawbars = [(1, 0.8), (2, 0.7), (3, 0.5), (4, 0.4), (5, 0.3), (6, 0.2), (8, 0.15)]
    wave = sum(amp * np.sin(2 * np.pi * freq * h * t) for h, amp in drawbars)
    # Slight click on attack, smooth release
    env = make_adsr(n, 0.005, 0.01, 1.0, 0.02, sr)
    wave = wave * env * velocity
    return _normalize(wave)


# ---------------------------------------------------------------------------
# Reverb helper (used by orchestra)
# ---------------------------------------------------------------------------

def apply_reverb(audio: np.ndarray, amount: float = 0.2,
                 sr: int = SAMPLE_RATE) -> np.ndarray:
    """Apply simple convolution reverb using a synthetic impulse response."""
    if amount < 0.01:
        return audio
    # Synthetic impulse: exponentially decaying noise
    ir_len = int(sr * (0.3 + amount * 1.5))
    ir_t = np.linspace(0, 1, ir_len)
    ir = np.random.randn(ir_len) * np.exp(-6.0 * ir_t / amount)
    ir = ir / (np.abs(ir).max() + 1e-10)
    wet = fftconvolve(audio.astype(np.float64), ir)[:len(audio)]
    result = (1.0 - amount) * audio + amount * wet
    peak = np.abs(result).max()
    if peak > 1e-10:
        result = result * (0.95 / peak)
    return result.astype(np.float32)
