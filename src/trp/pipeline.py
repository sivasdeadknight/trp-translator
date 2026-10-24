# Copyright (C) 2026 Sivas
# SPDX-License-Identifier: GPL-3.0-or-later
# This file is part of trp. See COPYING for the full license text.

"""Pipeline: protection -> backend translation -> restoration."""

from __future__ import annotations

from .backends import ArgosBackend, BackendError, OllamaBackend
from .config import Config
from .segment import protect, restore


def build_backend(name: str, config: Config) -> ArgosBackend | OllamaBackend:
    if name == "argos":
        return ArgosBackend(source=config.source, target=config.target)
    if name == "ollama":
        return OllamaBackend(
            source=config.source,
            target=config.target,
            url=config.ollama_url,
            model=config.ollama_model,
            timeout=config.ollama_timeout,
            prompt_style=config.ollama_prompt,
        )
    raise BackendError(f"bilinmeyen backend: {name!r} (argos | ollama)")


def translate_prompt(text: str, backend: ArgosBackend | OllamaBackend) -> tuple[str, list[int]]:
    """Translate one prompt. Returns (english_text, lost_span_ids).

    With a protection-capable backend, code-like segments are replaced with
    placeholders before translation and restored afterwards; ids the backend
    dropped are reported so the CLI can warn. Data loss never happens silently.
    """
    if backend.needs_protection:
        protected, originals = protect(text)
        translated = backend.translate(protected)
        return restore(translated, originals)
    return backend.translate(text), []
