# Copyright (C) 2026 Sivas
# SPDX-License-Identifier: GPL-3.0-or-later
# This file is part of trp. See COPYING for the full license text.

"""Voice capture/transcription tests — no microphone, model download, or network."""

from __future__ import annotations

import io
import os
import socket
import sys
import types
import wave
from pathlib import Path

import pytest

from trp import cli, voice
from trp.config import Config
from trp.voice import VoiceError, record_audio, transcribe_audio


class FakeSegment:
    def __init__(self, text: str) -> None:
        self.text = text


class FakeWhisperModel:
    init_args: tuple | None = None
    transcribe_args: tuple | None = None
    texts: list[str] = ["  şu bugı ", " düzelt "]

    def __init__(self, model_name: str, device: str, compute_type: str) -> None:
        FakeWhisperModel.init_args = (model_name, device, compute_type)

    def transcribe(self, path: str, **options):
        FakeWhisperModel.transcribe_args = (path, options)
        return (FakeSegment(text) for text in FakeWhisperModel.texts), object()


class FakeProcess:
    last_command: list[str] | None = None

    def __init__(self, command, **_kwargs) -> None:
        FakeProcess.last_command = command
        self.returncode: int | None = None
        self.stderr = io.BytesIO(b"")
        Path(command[-1]).write_bytes(b"\x00\x00" * 16_000)

    def poll(self):
        return self.returncode

    def send_signal(self, sig) -> None:
        self.returncode = -sig

    def wait(self, timeout=None):
        if self.returncode is None:
            self.returncode = 0
        return self.returncode

    def kill(self) -> None:
        self.returncode = -9


@pytest.fixture(autouse=True)
def isolated_config(monkeypatch, tmp_path):
    monkeypatch.setenv("TRP_CONFIG", str(tmp_path / "missing.toml"))
    FakeWhisperModel.init_args = None
    FakeWhisperModel.transcribe_args = None
    FakeWhisperModel.texts = ["  şu bugı ", " düzelt "]


def _fake_whisper(monkeypatch) -> None:
    module = types.ModuleType("faster_whisper")
    module.WhisperModel = FakeWhisperModel
    monkeypatch.setitem(sys.modules, "faster_whisper", module)


def test_transcribe_audio_passes_local_options(monkeypatch, tmp_path):
    _fake_whisper(monkeypatch)
    audio = tmp_path / "prompt.wav"
    audio.write_bytes(b"RIFF")

    text = transcribe_audio(
        audio,
        model_name="small",
        language="tr",
        device="cpu",
        compute_type="int8",
        initial_prompt="OpenCode, trp",
    )

    assert text == "şu bugı düzelt"
    assert FakeWhisperModel.init_args == ("small", "cpu", "int8")
    path, options = FakeWhisperModel.transcribe_args
    assert path == str(audio)
    assert options["language"] == "tr"
    assert options["task"] == "transcribe"
    assert options["vad_filter"] is True
    assert options["initial_prompt"] == "OpenCode, trp"
    assert options["condition_on_previous_text"] is False


def test_transcribe_audio_rejects_silence(monkeypatch, tmp_path):
    _fake_whisper(monkeypatch)
    FakeWhisperModel.texts = ["   "]
    audio = tmp_path / "silence.wav"
    audio.write_bytes(b"RIFF")

    with pytest.raises(VoiceError, match="konuşma algılanamadı"):
        transcribe_audio(audio)


def test_transcribe_audio_without_optional_dependency(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    audio = tmp_path / "prompt.wav"
    audio.write_bytes(b"RIFF")

    with pytest.raises(VoiceError, match="ses desteği kurulu değil"):
        transcribe_audio(audio)


def test_transcribe_audio_missing_file_does_not_import_whisper(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)

    with pytest.raises(VoiceError, match="ses dosyası bulunamadı"):
        transcribe_audio(tmp_path / "yok.wav")


def test_write_wav_wraps_raw_pcm(tmp_path):
    raw = tmp_path / "prompt.pcm"
    raw.write_bytes(b"\x01\x00" * 16_000 + b"\x02")  # odd trailing byte is dropped
    destination = tmp_path / "prompt.wav"

    voice._write_wav(raw, destination, 16_000)

    with wave.open(str(destination), "rb") as output:
        assert output.getnchannels() == 1
        assert output.getsampwidth() == 2
        assert output.getframerate() == 16_000
        assert output.getnframes() == 16_000


def test_record_audio_uses_default_source_and_wraps(monkeypatch, tmp_path):
    monkeypatch.setattr(voice.shutil, "which", lambda _name: "/usr/bin/parecord")
    monkeypatch.setattr(voice.subprocess, "Popen", FakeProcess)
    monkeypatch.setattr(voice, "STARTUP_GRACE_SECONDS", 0)
    destination = tmp_path / "prompt.wav"

    assert record_audio(destination, seconds=0.01) == destination

    command = FakeProcess.last_command
    assert command[0] == "parecord"
    assert "--raw" in command
    assert "--rate=16000" in command
    assert "--channels=1" in command
    assert "--format=s16le" in command
    assert not any(arg.startswith("--device=") for arg in command)
    with wave.open(str(destination), "rb") as output:
        assert output.getframerate() == 16_000
        assert output.getnframes() == 16_000
    assert not destination.with_suffix(".pcm").exists()


def test_record_audio_passes_configured_microphone(monkeypatch, tmp_path):
    monkeypatch.setattr(voice.shutil, "which", lambda _name: "/usr/bin/parecord")
    monkeypatch.setattr(voice.subprocess, "Popen", FakeProcess)
    monkeypatch.setattr(voice, "STARTUP_GRACE_SECONDS", 0)

    record_audio(tmp_path / "prompt.wav", seconds=0.01, device="my-source")

    assert "--device=my-source" in FakeProcess.last_command


def test_record_audio_requires_parecord(monkeypatch, tmp_path):
    monkeypatch.setattr(voice.shutil, "which", lambda _name: None)

    with pytest.raises(VoiceError, match="parecord bulunamadı"):
        record_audio(tmp_path / "prompt.wav", seconds=0.01)


def test_record_audio_requires_terminal_or_pipe_without_seconds(monkeypatch, tmp_path):
    monkeypatch.setattr(voice.shutil, "which", lambda _name: "/usr/bin/parecord")
    monkeypatch.setattr(voice.sys, "stdin", io.StringIO())

    with pytest.raises(VoiceError, match="--seconds"):
        record_audio(tmp_path / "prompt.wav")


def test_record_audio_rejects_regular_file_stdin(monkeypatch, tmp_path):
    monkeypatch.setattr(voice.shutil, "which", lambda _name: "/usr/bin/parecord")
    regular = (tmp_path / "input.txt").open("w+")
    monkeypatch.setattr(voice.sys, "stdin", regular)
    try:
        with pytest.raises(VoiceError, match="--seconds"):
            record_audio(tmp_path / "prompt.wav")
    finally:
        regular.close()


def test_record_audio_accepts_piped_stdin(monkeypatch, tmp_path):
    monkeypatch.setattr(voice.shutil, "which", lambda _name: "/usr/bin/parecord")
    monkeypatch.setattr(voice.subprocess, "Popen", FakeProcess)
    monkeypatch.setattr(voice, "STARTUP_GRACE_SECONDS", 0)
    read_fd, write_fd = os.pipe()
    reader = os.fdopen(read_fd, "r")
    monkeypatch.setattr(voice.sys, "stdin", reader)
    try:
        os.write(write_fd, b"\n")
        os.close(write_fd)
        write_fd = -1
        destination = tmp_path / "prompt.wav"

        assert record_audio(destination) == destination
        assert destination.is_file()
    finally:
        reader.close()
        if write_fd >= 0:
            os.close(write_fd)


def test_record_audio_accepts_socketpair_stdin(monkeypatch, tmp_path):
    # Node gives child stdio a socketpair, not a FIFO.
    monkeypatch.setattr(voice.shutil, "which", lambda _name: "/usr/bin/parecord")
    monkeypatch.setattr(voice.subprocess, "Popen", FakeProcess)
    monkeypatch.setattr(voice, "STARTUP_GRACE_SECONDS", 0)
    child, parent = socket.socketpair()
    reader = os.fdopen(os.dup(child.fileno()), "r")
    monkeypatch.setattr(voice.sys, "stdin", reader)
    try:
        parent.sendall(b"\n")
        destination = tmp_path / "prompt.wav"

        assert record_audio(destination) == destination
        assert destination.is_file()
    finally:
        reader.close()
        child.close()
        parent.close()


def test_record_audio_enter_stops_recording(monkeypatch, tmp_path):
    class FakeTTY(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.setattr(voice.shutil, "which", lambda _name: "/usr/bin/parecord")
    monkeypatch.setattr(voice.subprocess, "Popen", FakeProcess)
    monkeypatch.setattr(voice, "STARTUP_GRACE_SECONDS", 0)
    monkeypatch.setattr(voice.sys, "stdin", FakeTTY("\n"))
    destination = tmp_path / "prompt.wav"

    assert record_audio(destination) == destination
    assert destination.is_file()


def test_cli_voice_file_transcribes_then_translates(monkeypatch, tmp_path, capsys):
    audio = tmp_path / "kayit.wav"
    audio.write_bytes(b"RIFF")
    captured: dict = {}

    def fake_transcribe(path, **options):
        captured["path"] = path
        captured["options"] = options
        return "merhaba"

    monkeypatch.setattr(cli, "transcribe_audio", fake_transcribe)
    monkeypatch.setattr(cli, "_translate", lambda text, config, args: ("hello", []))

    code = cli.main(["--voice-file", str(audio), "--voice-model", "tiny"])

    assert code == 0
    out, err = capsys.readouterr()
    assert out.strip() == "hello"
    assert "trp: TR: merhaba" in err
    assert captured["path"] == audio
    assert captured["options"]["model_name"] == "tiny"
    assert captured["options"]["language"] == "tr"
    assert captured["options"]["device"] == "cpu"
    assert captured["options"]["compute_type"] == "int8"
    assert "session_move" in captured["options"]["initial_prompt"]


def test_cli_voice_records_configured_seconds(monkeypatch, tmp_path, capsys):
    recorded: dict = {}

    def fake_record(destination, *, seconds, device):
        recorded.update(seconds=seconds, device=device)
        destination.write_bytes(b"RIFF")
        return destination

    monkeypatch.setattr(cli, "record_audio", fake_record)
    monkeypatch.setattr(cli, "transcribe_audio", lambda path, **options: "test yaz")
    monkeypatch.setattr(cli, "_translate", lambda text, config, args: ("write tests", []))

    code = cli.main(["--voice", "--seconds", "2.5"])

    assert code == 0
    assert recorded == {"seconds": 2.5, "device": ""}
    out, err = capsys.readouterr()
    assert out.strip() == "write tests"
    assert "trp: TR: test yaz" in err


def test_cli_rejects_voice_and_text_together(capsys):
    code = cli.main(["--voice", "merhaba"])

    assert code == 2
    assert "ses modunda" in capsys.readouterr().err


def test_cli_rejects_seconds_with_voice_file(tmp_path, capsys):
    code = cli.main(["--voice-file", str(tmp_path / "a.wav"), "--seconds", "3"])

    assert code == 2
    assert "--voice-file" in capsys.readouterr().err


def test_cli_reports_voice_errors(monkeypatch, tmp_path, capsys):
    def fail(path, **options):
        raise VoiceError("kayıtta konuşma algılanamadı.")

    audio = tmp_path / "sessiz.wav"
    audio.write_bytes(b"RIFF")
    monkeypatch.setattr(cli, "transcribe_audio", fail)

    code = cli.main(["--voice-file", str(audio)])

    assert code == 1
    assert "konuşma algılanamadı" in capsys.readouterr().err


def test_config_voice_defaults_and_overrides(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        'voice_model = "medium"\n'
        'voice_mic = "my-source"\n'
        'voice_language = ""\n',
        encoding="utf-8",
    )

    config = Config.load(path)

    assert config.voice_model == "medium"
    assert config.voice_mic == "my-source"
    assert config.voice_language == ""
    assert config.voice_device == "cpu"
    assert config.voice_compute_type == "int8"
    assert "session_move" in config.voice_prompt
