"""Offline Local Voice-to-Design Bridge (`whisper-cli` / `whisper.cpp`).

Keeps microphone audio 100% local on the engineer's Linux machine without sending
voice commands to cloud transcription APIs. Detects installed `whisper-cli` /
`whisper-cpp` binaries and runs local speech-to-text on uploaded WAV/OGG/MP3 clips.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


def detect_whisper() -> dict[str, Any]:
    """Detect locally installed whisper.cpp / whisper-cli binary and model path."""
    for cmd in ("whisper-cli", "whisper-cpp", "whisper"):
        found = shutil.which(cmd)
        if found:
            model = os.environ.get("TVASHTER_WHISPER_MODEL", "")
            return {
                "installed": True,
                "binary": found,
                "model_path": model,
                "ready": bool(model and Path(model).exists()) or cmd == "whisper",
            }
    return {
        "installed": False,
        "binary": None,
        "model_path": os.environ.get("TVASHTER_WHISPER_MODEL", ""),
        "ready": False,
        "install_hint": "Install whisper.cpp (`sudo apt install whisper.cpp` or build `whisper-cli`) and set TVASHTER_WHISPER_MODEL=/path/to/ggml-base.en.bin",
    }


def transcribe_audio_file(
    audio_path: Path,
    *,
    model_path: str | None = None,
    language: str = "en",
    timeout: int = 30,
) -> dict[str, Any]:
    """Transcribe a local audio recording offline via whisper.cpp / whisper-cli."""
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    info = detect_whisper()
    if not info["installed"] or not info["binary"]:
        return {
            "ok": False,
            "engine": "unavailable",
            "text": "",
            "install_hint": info.get("install_hint", ""),
        }

    binary = str(info["binary"])
    model = model_path or str(info.get("model_path") or "")

    if Path(binary).name in ("whisper-cli", "whisper-cpp"):
        if not model or not Path(model).exists():
            return {
                "ok": False,
                "engine": Path(binary).name,
                "text": "",
                "error": "Whisper GGML model not configured. Set TVASHTER_WHISPER_MODEL.",
            }
        cmd = [binary, "-m", model, "-l", language, "-nt", "-f", str(audio_path)]
    else:
        cmd = [binary, str(audio_path), "--language", language, "--output_format", "txt"]

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    text = " ".join(line.strip() for line in proc.stdout.splitlines() if line.strip())
    return {
        "ok": proc.returncode == 0 and bool(text),
        "engine": Path(binary).name,
        "text": text,
        "exit_code": proc.returncode,
        "stderr": proc.stderr.strip()[:400],
    }
