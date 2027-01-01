import importlib.util
import platform
import sys
from pathlib import Path
from typing import List, Dict, Optional

from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio

PARAKEET_MODEL = "mlx-community/parakeet-tdt-0.6b-v2"  # English only

def parakeet_available() -> bool:
    """True on an Apple Silicon Mac with parakeet-mlx installed."""
    return (
        sys.platform == "darwin"
        and platform.machine() == "arm64"
        and importlib.util.find_spec("parakeet_mlx") is not None
    )

def is_english(audio_path: Path) -> bool:
    """Detects the spoken language with the tiny Whisper model."""
    model = WhisperModel("tiny", device="cpu", compute_type="int8")
    language, probability, _ = model.detect_language(
        decode_audio(str(audio_path)), vad_filter=True, language_detection_segments=3
    )
    return language == "en" and probability >= 0.5

def resolve_engine(audio_path: Path, engine: str = "auto",
                   model_size: Optional[str] = None, device: str = "auto") -> str:
    """
    Picks 'parakeet' or 'whisper'.

    In auto mode, asking for a Whisper model or a device means Whisper.
    Otherwise Parakeet is used for English audio where it is available.
    """
    if engine != "auto":
        return engine
    if model_size or device != "auto" or not parakeet_available():
        return "whisper"
    return "parakeet" if is_english(audio_path) else "whisper"

def transcribe_audio(audio_path: Path, model_size: Optional[str] = None,
                     device: str = "auto", engine: str = "auto",
                     info: Optional[Dict] = None) -> List[Dict]:
    """
    Transcribes audio using Parakeet (Apple Silicon, English) or faster-whisper.

    Args:
        audio_path: Path to the audio file.
        model_size: Whisper model size (e.g., 'base', 'medium', 'large-v3').
        device: Device for Whisper ('cpu', 'cuda', 'auto').
        engine: 'auto', 'parakeet' or 'whisper'.
        info: If given, info['fallback'] is set when auto mode had to
            fall back to Whisper because of an error.
    """
    try:
        chosen = resolve_engine(audio_path, engine, model_size, device)
        print(f"Engine: {chosen}", file=sys.stderr)
        if chosen == "parakeet":
            return _transcribe_parakeet(audio_path)
    except Exception as e:
        # An explicit --engine parakeet should fail loudly
        if engine != "auto":
            raise
        print(f"Warning: Parakeet unavailable ({type(e).__name__}: {e}). "
              "Using Whisper.", file=sys.stderr)
        if info is not None:
            info["fallback"] = True
    return _transcribe_whisper(audio_path, model_size or "base", device)

def _transcribe_parakeet(audio_path: Path) -> List[Dict]:
    from parakeet_mlx import from_pretrained

    model = from_pretrained(PARAKEET_MODEL)
    # Chunking keeps memory flat on long recordings
    result = model.transcribe(str(audio_path), chunk_duration=120, overlap_duration=15)
    return [
        {"start": s.start, "end": s.end, "text": s.text.strip()}
        for s in result.sentences
    ]

def _transcribe_whisper(audio_path: Path, model_size: str, device: str) -> List[Dict]:
    # Use int8 quantization for CPU, float16 for GPU by default
    compute_type = "int8" if device == "cpu" else "default"

    model = WhisperModel(model_size, device=device, compute_type=compute_type)
    segments, info = model.transcribe(str(audio_path), beam_size=5)

    transcript = []
    for segment in segments:
        transcript.append({
            "start": segment.start,
            "end": segment.end,
            "text": segment.text.strip()
        })
    return transcript
