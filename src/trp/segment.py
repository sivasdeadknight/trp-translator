# Copyright (C) 2026 Sivas
# SPDX-License-Identifier: GPL-3.0-or-later
# This file is part of trp. See COPYING for the full license text.

"""Code/identifier protection for prompt translation.

Splits a prompt into translatable prose and protected segments (fenced code
blocks, inline code, URLs, file paths, CLI flags, technical identifiers),
replaces the protected segments with `[[n]]` placeholders (tested to survive
argostranslate untouched), and restores the originals after translation.

The intended invariant: round-tripping `protect` -> `restore` with no
translation in between yields the input byte-for-byte, and even when the
translator reorders placeholders, restoration is keyed by id.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PLACEHOLDER = "[[{0}]]"
PLACEHOLDER_RE = re.compile(r"\[\[(\d{1,4})\]\]")

_FILE_EXTS = (
    "tsx|ts|jsx|js|mjs|cjs|json|jsonc|py|pyi|rs|go|c|h|cc|cpp|hpp|cs|java|kt|kts|"
    "rb|php|swift|sh|bash|zsh|fish|toml|yaml|yml|xml|html|htm|css|scss|less|sql|md|"
    "lock|ini|cfg|conf|env|tf|tfvars|proto|graphql|gql|vue|svelte|astro|dart|lua|"
    "pl|pm|ex|exs|zig|nim|bat|ps1|txt|csv|tsv|sum|mod|gradle|makefile|mk|"
    "gitignore|dockerfile"
)

# Ordered by priority: earlier patterns win overlapping regions. Code patterns
# come first so a fenced block containing, say, a literal "[[n]]" is claimed by
# the fence as one span rather than being cut open.
_PROTECTED_PATTERNS: tuple[re.Pattern, ...] = (
    # fenced code block (tolerates an unterminated fence)
    re.compile(r"```.*?(?:```|\Z)", re.S),
    # inline code span
    re.compile(r"`[^`\n]+`"),
    # markdown link or <url> autolink
    re.compile(r"\[[^\]\n]*\]\([^)\s]+\)|<https?://\S+>"),
    # url
    re.compile(r"https?://[^\s`<>\"()\[\]{}|]+"),
    # email
    re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),
    # absolute / home / relative-dot path with at least one slash
    re.compile(r"(?:~|\.{1,2})?/(?:[\w@+\-.]+/)*[\w@+\-.]+"),
    # relative path or slash-phrase with at least one middle slash
    re.compile(r"\w[\w@+\-.]*(?:/\w[\w@+\-.]*)+"),
    # filename with a known code/config extension
    re.compile(rf"[\w@+\-]+\.(?:{_FILE_EXTS})\b", re.I),
    # dotted version numbers (3.12, 2.11.0)
    re.compile(r"\b\d+(?:\.\d+)+\b"),
    # CLI flags, optionally with a value (--lang en, -m, --model=qwen3:4b)
    re.compile(r"(?:^|(?<=\s)|(?<=\())-{1,2}[A-Za-z][\w\-]*(?:=[^\s]+)?"),
    # snake_case / UPPER_SNAKE identifiers
    re.compile(r"\b[A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b"),
    # literal "[[n]]" in the user's own prompt: protected as-is so restoration
    # never mistakes user text for our placeholders. Must come after code
    # patterns: text inside code is already covered.
    PLACEHOLDER_RE,
)
# hexadecimal commit hashes (require a digit so prose words never match)
_HEX_RE = re.compile(r"\b(?=\w*[0-9])(?=\w*[a-fA-F])[0-9a-fA-F]{7,40}\b")
_WORD_RE = re.compile(r"\w+")


@dataclass
class Span:
    start: int
    end: int
    text: str


_WHITELIST_ALLCAPS = {
    "api", "http", "https", "cli", "url", "uri", "json", "xml", "sql", "css",
    "html", "yaml", "toml", "cpu", "gpu", "ram", "ascii", "utf", "utf8",
    "utf16", "llm", "ai", "git", "npm", "pip", "uv", "oauth", "cdn", "tls",
    "ssl", "ssh", "uuid", "regex", "rest", "grpc", "sdk", "png", "jpg", "k8s",
    "psql", "mysql", "sqlite", "docker", "ok", "trp",
}


def _is_technical_word(token: str) -> bool:
    """Underscored, mixed-case (camelClass) or letter+digit words are code-like.

    Plain all-caps words are protected only if they are known technical
    acronyms ("SADECE" and other shouting-in-Turkish must still translate).
    """
    if "_" in token:
        return True
    if token[0].isascii() and token[0].isalpha() and any(c.isdigit() for c in token):
        return True
    for a, b in zip(token, token[1:]):
        if a.isascii() and a.islower() and b.isascii() and b.isupper():
            return True
    if len(token) >= 2 and token.isascii() and token.isalpha() and token.isupper():
        return token.lower() in _WHITELIST_ALLCAPS
    return False


def _collect(text: str) -> list[Span]:
    accepted: list[Span] = []

    def consider(start: int, end: int, span_text: str) -> None:
        if start == end:
            return
        # first pattern to claim a region wins; later overlapping matches drop
        if any(s.start < end and start < s.end for s in accepted):
            return
        accepted.append(Span(start, end, span_text))

    for pattern in _PROTECTED_PATTERNS:
        for match in pattern.finditer(text):
            consider(match.start(), match.end(), match.group())

    for match in _HEX_RE.finditer(text):
        consider(match.start(), match.end(), match.group())

    for match in _WORD_RE.finditer(text):
        if _is_technical_word(match.group()):
            consider(match.start(), match.end(), match.group())

    accepted.sort(key=lambda s: s.start)
    return accepted


def protect(text: str) -> tuple[str, list[str]]:
    """Return (placeholder_text, originals). Placeholders are 0-indexed by position."""
    spans = _collect(text)
    originals: list[str] = []
    parts: list[str] = []
    pos = 0
    for i, span in enumerate(spans):
        parts.append(text[pos : span.start])
        parts.append(PLACEHOLDER.format(i))
        originals.append(span.text)
        pos = span.end
    parts.append(text[pos:])
    return "".join(parts), originals


def restore(translated: str, originals: list[str]) -> tuple[str, list[int]]:
    """Re-insert originals into placeholder positions.

    Returns (result, lost_ids). Ids the translator dropped are appended at the
    end inside an explicit marker -- they are never silently discarded.
    """
    seen: set[int] = set()

    def repl(match: re.Match) -> str:
        index = int(match.group(1))
        if 0 <= index < len(originals):
            seen.add(index)
            return originals[index]
        return match.group(0)  # unknown id: leave untouched

    result = PLACEHOLDER_RE.sub(repl, translated)
    lost = [i for i in range(len(originals)) if i not in seen]
    if lost:
        result += "\n[untranslated segments: " + " | ".join(originals[i] for i in lost) + "]"
    return result, lost
