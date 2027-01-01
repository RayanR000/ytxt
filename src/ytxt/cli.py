import argparse
import sys
import hashlib
import re
import shutil
from pathlib import Path
from .downloader import download_audio
from .transcriber import transcribe_audio, parakeet_available
from .formatter import format_transcript
from .cache import read_cache, write_cache

def check_dependencies():
    """Verify that system dependencies are installed."""
    if not shutil.which("ffmpeg"):
        print("Error: 'ffmpeg' not found on your system.", file=sys.stderr)
        print("ytxt requires ffmpeg to extract audio from videos.", file=sys.stderr)
        print("\nInstallation help:", file=sys.stderr)
        print("  macOS:  brew install ffmpeg", file=sys.stderr)
        print("  Linux:  sudo apt install ffmpeg", file=sys.stderr)
        print("  Windows: Download from https://ffmpeg.org/download.html", file=sys.stderr)
        sys.exit(1)

def parse_args():
    parser = argparse.ArgumentParser(description="ytxt: Local YouTube transcript CLI")
    parser.add_argument("url", help="YouTube/Audio URL or local file path to transcribe")
    parser.add_argument("--output", help="Output file path")
    parser.add_argument("--format", choices=["text", "markdown", "srt", "json"], default="text", help="Output format")
    parser.add_argument("--model", help="Whisper model to use (default: base). Implies the Whisper engine")
    parser.add_argument("--engine", choices=["auto", "parakeet", "whisper"], default="auto", help="auto uses Parakeet for English audio on Apple Silicon")
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto", help="Device to use for computation")
    parser.add_argument("--timestamps", action="store_true", help="Include timestamps in output")
    parser.add_argument("--no-cache", action="store_true", help="Skip cache usage")
    
    args = parser.parse_args()
    if args.engine == "parakeet":
        if args.model or args.device != "auto":
            parser.error("--model and --device only apply to the Whisper engine")
        if not parakeet_available():
            parser.error("Parakeet needs an Apple Silicon Mac, Python 3.10+ and parakeet-mlx")
    return args

def main():
    check_dependencies()
    args = parse_args()
    
    input_path = Path(args.url)
    
    # Check if local file
    if input_path.exists() and input_path.is_file():
        audio_file = input_path
        # Use absolute path for consistent cache key
        cache_key = hashlib.md5(str(input_path.absolute()).encode()).hexdigest()
        print(f"Using local file: {input_path}", file=sys.stderr)
    else:
        # It's a URL
        # The key covers the settings, so changing them re-transcribes
        cache_key = hashlib.md5(f"{args.url}|{args.engine}|{args.model}".encode()).hexdigest()
        
        # Check cache first
        transcript = None
        if not args.no_cache:
            transcript = read_cache(cache_key)
            if transcript:
                print("Using cached transcript...", file=sys.stderr)
        
        if not transcript:
            print(f"Downloading audio from {args.url}...", file=sys.stderr)
            audio_file = download_audio(args.url)
            print("Transcribing...", file=sys.stderr)
            info = {}
            transcript = transcribe_audio(audio_file, args.model, args.device, args.engine, info)
            # Don't cache a fallback, so a later run can use Parakeet
            if not info.get("fallback"):
                write_cache(cache_key, transcript)
            # Cleanup temp file
            if audio_file.exists():
                audio_file.unlink()
        else:
            # We already have the transcript from cache
            pass

    # Ensure transcript is loaded (from file transcription or cached/downloaded)
    if 'transcript' not in locals():
        print("Transcribing...", file=sys.stderr)
        transcript = transcribe_audio(audio_file, args.model, args.device, args.engine)
    
    output = format_transcript(transcript, args.format, args.timestamps)
    
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output)
        print(f"Transcript saved to {out_path}", file=sys.stderr)
    else:
        print(output)

