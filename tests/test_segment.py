# Copyright (C) 2026 Sivas
# SPDX-License-Identifier: GPL-3.0-or-later
# This file is part of trp. See COPYING for the full license text.

"""Unit tests for segment.py — pure, no argostranslate required.

The core invariant: protect() -> restore() round-trips byte-identically, and
restoration is keyed by placeholder id (survives reordering).
"""

import pytest

from trp.segment import PLACEHOLDER_RE, protect, restore

SAMPLES = [
    "Şu bugı düzelt ve testleri koştur.",
    "src/trp/cli.py dosyasındaki session_move fonksiyonunu düzelt. --verbose ile çalıştır.",
    "```python\nprint('merhaba')\nprint('dünya')\n```\nYukarıdaki kodu açıkla.",
    "Kontrol et https://example.com/a/b?x=1 adresini, admin@example.com mailini ve 3.12 sürümünü.",
    "`config.toml` içinde trp ayarı var; commit a3f8bc1 mikrofon çakışıyor.",
    "Kullanıcı [[0]] literalsini kendisi yazmış — çakışma olmamalı.",
    "Repository şu: https://github.com/user/repo.tf --clone 1.5m",
    "folders/MyProject/rides.config.json dosyasını denetle",
    "``` ini\nmodel=qwen3:4b\n```\nAyıklanmış banner id OpenCodealfa.",
]


@pytest.mark.parametrize("sample", SAMPLES)
def test_roundtrip_is_byte_exact(sample):
    protected, originals = protect(sample)
    assert PLACEHOLDER_RE.sub("", protected) != "" or sample == ""
    restored, lost = restore(protected, originals)
    assert restored == sample
    assert lost == []


def test_identifiers_and_flags_are_protected():
    protected, originals = protect("`session_move` çağır. --verbose ile 3.12 test et.")
    assert "[[0]]" in protected  # inline code: session_move
    assert "session_move çağır" not in protected
    assert any("session_move" in o for o in originals)
    assert any("--verbose" in o for o in originals)
    assert any("3.12" in o for o in originals)


def test_fenced_block_is_protected_as_one_span():
    text = "önce\n```py\nx(---):\n  return [[7]]\n```\nsonra"
    protected, originals = protect(text)
    assert len(originals) == 1  # fence covers everything, incl. the inner [[7]]
    assert originals[0] == "```py\nx(---):\n  return [[7]]\n```"
    restored, _ = restore(protected, originals)
    assert restored == text


def test_restore_is_keyed_by_id_after_reordering():
    _, originals = protect("`alpha_beta` çalıştır sonra --verbose ile dene")
    assert len(originals) >= 2
    first, second = originals[0], originals[1]
    # placeholders deliberately shuffled: id-based restore must still map correctly
    translated = f"{second} sonra [[1]] ve [[0]]"
    restored, lost = restore(translated, originals)
    assert lost == []
    assert restored == f"{second} sonra {second} ve {first}"


def test_lost_ids_are_reported_and_appended_not_dropped():
    # simulate a translator that dropped placeholder 1
    translated = "fix [[0]] now"
    originals = ["bug.txt", "session_move"]
    restored, lost = restore(translated, originals)
    assert lost == [1]
    assert restored.endswith("[untranslated segments: session_move]")
    assert "bug.txt" in restored


def test_technical_word_classifier():
    from trp.segment import _is_technical_word

    assert _is_technical_word("session_move")
    assert _is_technical_word("openCode")
    assert _is_technical_word("camelCase")
    assert _is_technical_word("v2")
    assert _is_technical_word("x86")
    assert _is_technical_word("HTTP")   # whitelisted technical acronym
    assert _is_technical_word("JSON")
    assert not _is_technical_word("SADECE")  # shouting in Turkish must translate
    assert not _is_technical_word("bugün")
    assert not _is_technical_word("cevap")
    assert not _is_technical_word("3")


def test_placeholder_literal_in_user_text_is_safe():
    # user's own [[7]] and our generated ids must not collide
    text = "[[7]] literalini koru, sonra ` ÖET7X5` dosyasını incele"
    protected, originals = protect(text)
    restored, lost = restore(protected, originals)
    assert restored == text
    assert lost == []
