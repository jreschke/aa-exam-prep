#!/usr/bin/env python3
"""
Transcribe-Videos.py

Uses faster-whisper (large-v3 model) to transcribe video files in the
SIM Videos folder. Generates .txt transcripts with medical terminology
accuracy, saved alongside the video files or to a transcripts folder.

Usage:
    python Transcribe-Videos.py                          # defaults to SIM Videos folder
    python Transcribe-Videos.py --folder "path/to/videos"
    python Transcribe-Videos.py --model large-v3
    python Transcribe-Videos.py --file "path/to/video.mp4"
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------
DEFAULT_VIDEO_DIR = Path(r"C:\Users\chris\Desktop\AADocs\SIM Videos")
DEFAULT_OUTPUT_DIR = Path(r"C:\Users\chris\Desktop\AADocs\SIM Transcripts")
DEFAULT_MODEL = "large-v3"
SUPPORTED_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".mp3", ".wav", ".m4a"}


def find_video_files(folder: Path) -> list[Path]:
    """Recursively find all video/audio files in `folder`."""
    files = []
    for ext in SUPPORTED_EXTENSIONS:
        files.extend(folder.rglob(f"*{ext}"))
    return sorted(files)


def format_timestamp(seconds: float) -> str:
    """Format seconds to SRT-style timestamp (HH:MM:SS,mmm)."""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds - int(seconds)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def detect_device(default_device: str, default_compute: str) -> tuple[str, str]:
    """Auto-detect CUDA availability and return (device, compute_type)."""
    if default_device != "auto":
        return default_device, default_compute

    try:
        import ctypes
        # Check for cuBLAS specifically (NVIDIA driver alone is not enough)
        for lib in ["cublas64_12.dll", "cublas64_11.dll", "cublas64_10.dll"]:
            try:
                ctypes.CDLL(lib)
                return "cuda", "float16"
            except OSError:
                continue
    except Exception:
        pass

    return "cpu", "int8"


def transcribe_file(
    video_path: Path,
    output_dir: Path,
    model_name: str,
    device: str = "auto",
    compute_type: str = "int8",
    language: str | None = None,
    initial_prompt: str | None = None,
) -> Path | None:
    """
    Transcribe a single video file using faster-whisper.
    Returns the path to the transcript file, or None on failure.
    """
    from faster_whisper import WhisperModel

    # Auto-detect device
    device, compute_type = detect_device(device, compute_type)

    print(f"\n{'='*70}")
    print(f"🎤 Transcribing: {video_path.name}")
    print(f"{'='*70}")

    try:
        # Load model (cached on subsequent runs)
        print(f"  Loading model '{model_name}' on {device} ({compute_type})...")
        model = WhisperModel(model_name, device=device, compute_type=compute_type)

        # Run transcription
        print(f"  Processing audio...")
        start = time.time()

        segments, info = model.transcribe(
            str(video_path),
            beam_size=5,
            language=language,
            initial_prompt=initial_prompt,
            vad_filter=True,          # Voice Activity Detection – filters out silence
            vad_parameters=dict(min_silence_duration_ms=500),
        )

        elapsed = time.time() - start
        duration_m = info.duration / 60 if info.duration else 0
        print(f"  ✅ Done in {elapsed:.1f}s  |  Audio duration: {duration_m:.1f}m")
        if info.language:
            print(f"  Detected language: {info.language} (p={info.language_probability:.2f})")

        # Build transcript output path
        transcript_path = output_dir / f"{video_path.stem}.txt"
        transcript_path.parent.mkdir(parents=True, exist_ok=True)

        # Write transcript with timestamps
        lines_written = 0
        with open(transcript_path, "w", encoding="utf-8") as f:
            for seg in segments:
                start_ts = format_timestamp(seg.start)
                end_ts = format_timestamp(seg.end)
                f.write(f"[{start_ts} --> {end_ts}] {seg.text.strip()}\n")
                lines_written += 1

        print(f"  📄 Saved: {transcript_path} ({lines_written} segments)")
        return transcript_path

    except Exception as e:
        print(f"  ❌ Error: {e}", file=sys.stderr)
        return None


def main():
    parser = argparse.ArgumentParser(
        description="Transcribe video files using faster-whisper (large-v3)."
    )
    parser.add_argument(
        "--folder",
        type=str,
        default=str(DEFAULT_VIDEO_DIR),
        help=f"Folder containing video files (default: {DEFAULT_VIDEO_DIR})",
    )
    parser.add_argument(
        "--file",
        type=str,
        default=None,
        help="Transcribe a single file instead of scanning a folder",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(DEFAULT_OUTPUT_DIR),
        help=f"Output folder for transcripts (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=DEFAULT_MODEL,
        help=f"Whisper model size: tiny, base, small, medium, large-v3 (default: {DEFAULT_MODEL})",
    )
    parser.add_argument(
        "--device",
        type=str,
        default="auto",
        help="Device: auto, cpu, cuda (default: auto)",
    )
    parser.add_argument(
        "--compute",
        type=str,
        default="int8",
        help="Compute type: float16 (CUDA), int8 (CPU), int8_float16, etc. (default: int8)",
    )
    parser.add_argument(
        "--language",
        type=str,
        default=None,
        help="Language code (e.g., 'en'). Auto-detected if omitted.",
    )
    parser.add_argument(
        "--prompt",
        type=str,
        default="Use proper punctuation and paragraph breaks. This is a medical simulation anesthesiology transcript containing medical terminology, drug names, procedures, and clinical scenarios.",
        help="Initial prompt to guide the transcription style",
    )

    args = parser.parse_args()

    # Gather video files
    if args.file:
        video_files = [Path(args.file)]
    else:
        video_dir = Path(args.folder)
        if not video_dir.is_dir():
            print(f"❌ Folder not found: {video_dir}", file=sys.stderr)
            sys.exit(1)
        video_files = find_video_files(video_dir)

    if not video_files:
        print(f"❌ No video files found in: {args.folder}")
        sys.exit(1)

    output_dir = Path(args.output)

    print(f"🎬 Found {len(video_files)} file(s)")
    print(f"📁 Output: {output_dir}")
    print(f"🤖 Model:  {args.model} on {args.device} ({args.compute})")
    print()

    # Transcribe each file
    success_count = 0
    fail_count = 0
    transcripts = []

    for i, vf in enumerate(video_files, 1):
        print(f"\n[{i}/{len(video_files)}]", end="")
        result = transcribe_file(
            video_path=vf,
            output_dir=output_dir,
            model_name=args.model,
            device=args.device,
            compute_type=args.compute,
            language=args.language,
            initial_prompt=args.prompt,
        )
        if result:
            success_count += 1
            transcripts.append(str(result))
        else:
            fail_count += 1

    # Summary
    print(f"\n{'='*70}")
    print(f"📊 SUMMARY")
    print(f"{'='*70}")
    print(f"  Total files:  {len(video_files)}")
    print(f"  ✅ Success:   {success_count}")
    print(f"  ❌ Failed:    {fail_count}")
    print(f"  📄 Transcripts in: {output_dir}")

    # Write a manifest for reference
    manifest_path = output_dir / "transcript_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "model": args.model,
                "files": [str(f) for f in video_files],
                "transcripts": transcripts,
                "success": success_count,
                "failed": fail_count,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"  📋 Manifest:  {manifest_path}")


if __name__ == "__main__":
    main()