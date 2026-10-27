# Copyright (C) 2026 Sivas
# SPDX-License-Identifier: GPL-3.0-or-later
# This file is part of trp. See COPYING for the full license text.

"""Config file loading for trp.

Config lives at ${TRP_CONFIG} or ${XDG_CONFIG_HOME:-~/.config}/trp/config.toml.
Unknown keys are ignored; every key has a default, so an empty config is valid.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path


class ConfigError(Exception):
    """Raised for unreadable/invalid config; the CLI turns this into a friendly message."""


@dataclass
class Config:
    backend: str = "argos"
    fallback: str = ""  # e.g. "ollama" — tried automatically if the backend fails
    source: str = "tr"
    target: str = "en"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:4b"
    ollama_prompt: str = "auto"  # auto | generic | translategemma
    ollama_timeout: float = 180.0
    voice_model: str = "large-v3-turbo"  # faster-whisper model name or local path
    voice_language: str = "tr"  # empty string = auto-detect
    voice_device: str = "cpu"
    voice_compute_type: str = "int8"
    voice_prompt: str = "OpenCode, trp, session_move, TypeScript, Python, CLI, plugin."
    voice_mic: str = ""  # PulseAudio/PipeWire source; empty = default source

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        if path is None:
            env = os.environ.get("TRP_CONFIG")
            if env:
                path = Path(env)
            else:
                config_home = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
                path = Path(config_home) / "trp" / "config.toml"
        data: dict = {}
        if path.is_file():
            try:
                with path.open("rb") as fh:
                    data = tomllib.load(fh)
            except tomllib.TOMLDecodeError as exc:
                raise ConfigError(f"{path} TOML olarak çözümlenemedi: {exc}") from exc
        known = {f.name for f in cls.__dataclass_fields__.values()}
        values = {key: value for key, value in data.items() if key in known}
        return cls(**values)
