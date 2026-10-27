# Copyright (C) 2026 Sivas
# SPDX-License-Identifier: GPL-3.0-or-later
# This file is part of trp. See COPYING for the full license text.

"""Local microphone capture and Turkish speech-to-text.

Recording uses `parecord` (PulseAudio/PipeWire), capturing raw mono PCM and
wrapping it in a WAV container with the standard library. Transcription uses
`faster-whisper`, which is an optional dependency (`trp[voice]`); the base
install stays lean.
"""

from __future__ import annotations

import os
import shutil
import signal
import stat
import subprocess
import sys
import time
import wave
from pathlib import Path

VOICE_SAMPLE_RATE = 16_000
MIN_RECORDING_SECONDS = 0.2
STARTUP_GRACE_SECONDS = 0.5
DEFAULT_INITIAL_PROMPT = "OpenCode, trp, session_move, TypeScript, Python, CLI, plugin."


class VoiceError(RuntimeError):
    """Raised when recording or transcription fails; the CLI prints a clean message."""


def _capture_command(raw_path: Path, device: str, sample_rate: int) -> list[str]:
    command = [
        "parecord",
        "--raw",
        f"--rate={sample_rate}",
        "--channels=1",
        "--format=s16le",
        "--client-name=trp",
        "--stream-name=trp voice prompt",
    ]
    if device:
        command.append(f"--device={device}")
    command.append(str(raw_path))
    return command


def _stop_capture(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.send_signal(signal.SIGTERM)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def _write_wav(raw_path: Path, destination: Path, sample_rate: int) -> None:
    data = raw_path.read_bytes()
    if len(data) % 2:  # s16le: drop a trailing partial sample
        data = data[:-1]
    with wave.open(str(destination), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(sample_rate)
        output.writeframes(data)


def _stdin_can_stop_recording() -> bool:
    """True when stdin can deliver the Enter that stops a recording.

    A terminal works interactively; a pipe, FIFO or socketpair lets another
    process (for example the OpenCode TUI plugin) send the newline. Node uses a
    socketpair for child stdio pipes, so both kinds are accepted. `/dev/null`
    and regular files would hit EOF immediately, so they are rejected up front.
    """
    if sys.stdin.isatty():
        return True
    try:
        mode = os.fstat(sys.stdin.fileno()).st_mode
    except (AttributeError, OSError, ValueError):
        return False
    return stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)


def record_audio(
    destination: Path,
    *,
    seconds: float | None = None,
    device: str = "",
    sample_rate: int = VOICE_SAMPLE_RATE,
) -> Path:
    """Record a mono 16 kHz WAV to `destination`.

    With `seconds`, recording stops automatically; otherwise it stops when the
    user presses Enter, or when a newline arrives on a piped stdin. `device` is
    a PulseAudio source name; an empty string uses the default source.
    """
    if shutil.which("parecord") is None:
        raise VoiceError(
            "parecord bulunamadı; ses kaydı için PulseAudio/PipeWire "
            "(paket: pulseaudio-utils) kurulu olmalı."
        )
    if seconds is not None and seconds <= 0:
        raise VoiceError("kayıt süresi sıfırdan büyük olmalı.")
    if seconds is None and not _stdin_can_stop_recording():
        raise VoiceError(
            "Enter ile durdurmak için terminal ya da açık bir stdin bağlantısı gerekli; "
            "yoksa --seconds N kullan."
        )

    raw_path = destination.with_suffix(".pcm")
    command = _capture_command(raw_path, device, sample_rate)

    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        raise VoiceError(f"kayıt başlatılamadı: {exc}") from exc

    try:
        time.sleep(STARTUP_GRACE_SECONDS)
        if process.poll() is not None:
            detail = process.stderr.read().decode("utf-8", "replace").strip()
            raise VoiceError(f"kayıt başlatılamadı{': ' + detail if detail else '.'}")

        if seconds is None:
            # flush: stderr can be block-buffered when the TUI pipes it.
            print("trp: kayıt hazır — konuş, bitirince Enter'a bas.", file=sys.stderr, flush=True)
            try:
                input()
            except EOFError:
                pass
        else:
            print(f"trp: {seconds:g} saniye kaydediliyor — konuş.", file=sys.stderr)
            deadline = time.monotonic() + seconds
            while process.poll() is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(0.1, remaining))
    finally:
        _stop_capture(process)
        detail = process.stderr.read().decode("utf-8", "replace").strip()

    minimum_bytes = int(sample_rate * 2 * MIN_RECORDING_SECONDS)
    if not raw_path.is_file() or raw_path.stat().st_size < minimum_bytes:
        raw_path.unlink(missing_ok=True)
        raise VoiceError(f"ses kaydı alınamadı{': ' + detail if detail else '.'}")

    try:
        _write_wav(raw_path, destination, sample_rate)
    finally:
        raw_path.unlink(missing_ok=True)
    return destination


def transcribe_audio(
    audio_path: Path,
    *,
    model_name: str = "large-v3-turbo",
    language: str = "tr",
    device: str = "cpu",
    compute_type: str = "int8",
    initial_prompt: str = DEFAULT_INITIAL_PROMPT,
) -> str:
    """Transcribe an audio file locally with faster-whisper and return the text."""
    if not audio_path.is_file():
        raise VoiceError(f"ses dosyası bulunamadı: {audio_path}")
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise VoiceError(
            "ses desteği kurulu değil; `uv tool install --force --editable '.[voice]'` "
            "veya `uv sync --extra voice` ile faster-whisper'ı kur."
        ) from exc

    try:
        model = WhisperModel(model_name, device=device, compute_type=compute_type)
        segments, _info = model.transcribe(
            str(audio_path),
            language=language or None,
            task="transcribe",
            beam_size=5,
            vad_filter=True,
            initial_prompt=initial_prompt or None,
            condition_on_previous_text=False,
        )
        text = " ".join(
            segment.text.strip() for segment in segments if segment.text.strip()
        ).strip()
    except Exception as exc:  # noqa: BLE001 — surface model/download/decode errors cleanly
        raise VoiceError(f"yazıya çevirme başarısız: {exc}") from exc

    if not text:
        raise VoiceError("kayıtta konuşma algılanamadı.")
    return text
