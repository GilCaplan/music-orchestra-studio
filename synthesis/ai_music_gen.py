"""
synthesis/ai_music_gen.py
Hardware-agnostic AI music generation using MusicGen (facebook/musicgen-*).

Device priority: MPS (Apple Silicon) → CUDA → CPU
Model is cached after first load to avoid repeated downloads.

Usage:
    from synthesis.ai_music_gen import generate_music, MusicParams, get_health
    path = generate_music(MusicParams(
        prompt="Upbeat jazz piano with walking bass",
        duration=10,
        guidance_scale=3.0,
        model_variant="small",
    ))

Standalone CLI:
    python synthesis/ai_music_gen.py --prompt "Heavy techno" --duration 8
"""

from __future__ import annotations
import os
import time
import warnings
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Config — override via environment or .env
# ---------------------------------------------------------------------------

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

_DEVICE_ENV  = os.environ.get('DEVICE_TYPE', '').upper()
_MODEL_ENV   = os.environ.get('MODEL_VARIANT', 'small')

EXPORTS_DIR  = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'exports'
)
os.makedirs(EXPORTS_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Device detection
# ---------------------------------------------------------------------------

def detect_device() -> str:
    """Return the best available device: 'mps', 'cuda', or 'cpu'."""
    if _DEVICE_ENV in ('MPS', 'CUDA', 'CPU'):
        return _DEVICE_ENV.lower()
    try:
        import torch
        if torch.backends.mps.is_available():
            return 'mps'
        if torch.cuda.is_available():
            return 'cuda'
    except ImportError:
        pass
    return 'cpu'

# ---------------------------------------------------------------------------
# Singleton model loader
# ---------------------------------------------------------------------------

class ModelLoader:
    """Loads and caches the MusicGen model to avoid redundant downloads."""

    _instance   = None
    _model      = None
    _processor  = None
    _variant    = None
    _device     = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def load(self, variant: str = 'small', device: str | None = None):
        """Return (processor, model), loading only when variant/device changes."""
        device = device or detect_device()
        if (self._model is not None and self._variant == variant
                and self._device == device):
            return self._processor, self._model

        try:
            import torch
        except ImportError:
            raise ImportError(
                'torch is required for MusicGen. pip install torch'
            )

        # ── Hide broken torchvision from transformers.
        # If torchvision is installed but mismatched with torch, transformers will crash 
        # on import. We explicitly tell transformers that vision is unavailable.
        try:
            from transformers.utils import import_utils
            import_utils._torchvision_available = False
        except ImportError:
            pass

        try:
            from transformers.models.musicgen.processing_musicgen import MusicgenProcessor
            from transformers.models.musicgen.modeling_musicgen import MusicgenForConditionalGeneration
        except Exception as e:
            # Re-raise as RuntimeError so app.py doesn't misinterpret it as missing dependencies.
            raise RuntimeError(
                f'Could not load MusicGen model classes: {e}. '
                'Your huggingface/transformers environment might be broken.'
            )

        model_id = f'facebook/musicgen-{variant}'
        dtype    = torch.float16 if device in ('cuda', 'mps') else torch.float32

        print(f'[MusicGen] Loading {model_id} on {device}…')
        self._processor = MusicgenProcessor.from_pretrained(model_id)
        self._model     = MusicgenForConditionalGeneration.from_pretrained(
            model_id, dtype=dtype,
        )
        if device != 'cpu':
            try:
                self._model = self._model.to(device)
            except Exception:
                self._model = self._model.to('cpu')
                device = 'cpu'

        self._model.eval()
        self._variant = variant
        self._device  = device
        print('[MusicGen] Ready.')
        return self._processor, self._model

    @property
    def is_loaded(self) -> bool:
        return self._model is not None


_loader = ModelLoader()

# ---------------------------------------------------------------------------
# Params dataclass
# ---------------------------------------------------------------------------

@dataclass
class MusicParams:
    prompt:         str   = 'Upbeat electronic music'
    duration:       int   = 10        # seconds
    guidance_scale: float = 3.0       # classifier-free guidance strength
    model_variant:  str   = 'small'   # 'small' or 'medium'
    output_dir:     str   = ''        # defaults to EXPORTS_DIR

# ---------------------------------------------------------------------------
# Generate
# ---------------------------------------------------------------------------

def generate_music(params: MusicParams) -> str:
    """Generate audio from a text prompt. Returns absolute path to the WAV file.

    Raises RuntimeError on OOM with actionable message.
    """
    import numpy as np
    import scipy.io.wavfile as wavfile
    import torch

    device = detect_device()
    processor, model = _loader.load(params.model_variant, device)

    # Approximate token count: MusicGen ~50 tokens/sec at 32kHz
    max_new_tokens = int(params.duration * 50)

    # Tokenise the prompt
    inputs = processor(
        text=[params.prompt],
        padding=True,
        return_tensors='pt',
    )
    if device != 'cpu':
        inputs = {k: v.to(device) if hasattr(v, 'to') else v
                  for k, v in inputs.items()}

    try:
        with torch.no_grad():
            audio_values = model.generate(
                **inputs,
                do_sample=True,
                guidance_scale=params.guidance_scale,
                max_new_tokens=max_new_tokens,
            )
    except RuntimeError as exc:
        msg = str(exc).lower()
        if 'out of memory' in msg or 'oom' in msg:
            raise RuntimeError(
                f'Out of memory on {device}. '
                'Try model_variant="small" or a shorter duration (<10s).'
            ) from exc
        raise

    # audio_values shape: (batch, channels, samples) — take first item
    audio_np = audio_values[0, 0].cpu().float().numpy()
    sample_rate = model.config.audio_encoder.sampling_rate

    # Normalise and convert to 16-bit PCM
    peak = np.abs(audio_np).max()
    if peak > 0:
        audio_np = audio_np / peak
    audio_int16 = (audio_np * 32767).astype(np.int16)

    out_dir  = params.output_dir or EXPORTS_DIR
    os.makedirs(out_dir, exist_ok=True)
    filename = f'musicgen_{int(time.time())}.wav'
    out_path = os.path.join(out_dir, filename)
    wavfile.write(out_path, sample_rate, audio_int16)

    return out_path

# ---------------------------------------------------------------------------
# Health / status
# ---------------------------------------------------------------------------

def get_health() -> dict:
    """Return hardware utilisation and model status."""
    info: dict = {
        'device':  detect_device(),
        'model':   _loader._variant or 'not loaded',
        'loaded':  _loader.is_loaded,
    }

    try:
        import psutil
        vm = psutil.virtual_memory()
        info['ram_used_gb']  = round(vm.used  / 1e9, 2)
        info['ram_total_gb'] = round(vm.total / 1e9, 2)
    except ImportError:
        pass

    try:
        import torch
        info['mps_available']  = torch.backends.mps.is_available()
        info['cuda_available'] = torch.cuda.is_available()
        if torch.cuda.is_available():
            info['vram_used_gb'] = round(torch.cuda.memory_allocated() / 1e9, 2)
    except ImportError:
        pass

    return info

# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='MusicGen CLI')
    parser.add_argument('--prompt',    default='Relaxing piano melody')
    parser.add_argument('--duration',  type=int,   default=10)
    parser.add_argument('--guidance',  type=float, default=3.0)
    parser.add_argument('--model',     default=_MODEL_ENV, choices=['small', 'medium'])
    args = parser.parse_args()

    p    = MusicParams(prompt=args.prompt, duration=args.duration,
                       guidance_scale=args.guidance, model_variant=args.model)
    path = generate_music(p)
    print(f'Saved: {path}')
