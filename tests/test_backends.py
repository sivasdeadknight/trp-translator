# Copyright (C) 2026 Sivas
# SPDX-License-Identifier: GPL-3.0-or-later
# This file is part of trp. See COPYING for the full license text.

"""Unit tests for OllamaBackend prompt construction — no network, no ollama needed."""

import pytest

from trp.backends import BackendError, OllamaBackend


def test_auto_detects_translategemma():
    backend = OllamaBackend(model="translategemma:4b")
    assert backend.prompt_style == "translategemma"
    messages = backend._messages("şu bugı düzelt")
    assert len(messages) == 1
    assert messages[0]["role"] == "user"
    content = messages[0]["content"]
    assert "Turkish (tr) to English (en) translator" in content
    assert "Produce only the English translation" in content
    assert content.rstrip().endswith("şu bugı düzelt")


def test_generic_style_keeps_system_prompt():
    backend = OllamaBackend(model="qwen3.5:4b")
    assert backend.prompt_style == "generic"
    messages = backend._messages("merhaba")
    assert messages[0]["role"] == "system"
    assert "Turkish to English" in messages[0]["content"]
    assert messages[1] == {"role": "user", "content": "merhaba"}


def test_explicit_override_wins():
    assert OllamaBackend(model="translategemma:4b", prompt_style="generic").prompt_style == "generic"
    assert OllamaBackend(model="qwen3.5:4b", prompt_style="translategemma").prompt_style == "translategemma"


def test_unknown_prompt_style_is_rejected():
    with pytest.raises(BackendError):
        OllamaBackend(model="qwen3.5:4b", prompt_style="bogus")
