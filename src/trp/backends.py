# Copyright (C) 2026 Sivas
# SPDX-License-Identifier: GPL-3.0-or-later
# This file is part of trp. See COPYING for the full license text.

"""Translation backends.

ArgosBackend  - local, offline, free. First choice.
OllamaBackend - optional fallback; needs ollama + a model installed locally,
                but handles nuance and jargon far better than the small Argos
                model. Receives the raw prompt and preserves code-like text
                via instructions instead of placeholders.
"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request


class BackendError(RuntimeError):
    """Raised when a backend cannot translate; the CLI turns this into a clean stderr message."""


_LANG_INFO = {
    "en": ("English", "en"),
    "tr": ("Turkish", "tr"),
    "zh": ("Simplified Chinese", "zh"),
}

# Official prompt template for the TranslateGemma Ollama model
# (https://ollama.com/library/translategemma). Dedicated MT models follow
# their published template best; keep it byte-faithful.
_TRANSLATEGEMMA_TEMPLATE = (
    "You are a professional {src} ({src_code}) to {tgt} ({tgt_code}) translator. "
    "Your goal is to accurately convey the meaning and nuances of the original "
    "{src} text while adhering to {tgt} grammar, vocabulary, and cultural sensitivities.\n"
    "Produce only the {tgt} translation, without any additional explanations or commentary. "
    "Please translate the following {src} text into {tgt}:\n\n\n{text} "
)


class ArgosBackend:
    """Local argostranslate (OpenNMT via ctranslate2). No network at translate time."""

    name = "argos"
    needs_protection = True

    def __init__(self, source: str = "tr", target: str = "en"):
        os.environ.setdefault("ARGOS_CHUNK_TYPE", "MINISBD")

        from argostranslate import package as argos_package
        from argostranslate import translate as argos_translate

        logging.getLogger("argostranslate").setLevel(logging.ERROR)

        self.source = source
        self.target = target
        self._ensure_pair(argos_package)
        self._translation = argos_translate.get_translation_from_codes(source, target)

    def _ensure_pair(self, argos_package) -> None:
        installed = any(
            p.from_code == self.source and p.to_code == self.target
            for p in argos_package.get_installed_packages()
        )
        if installed:
            return
        try:
            argos_package.update_package_index()
            candidates = [
                p
                for p in argos_package.get_available_packages()
                if p.from_code == self.source and p.to_code == self.target
            ]
        except (urllib.error.URLError, OSError) as exc:
            raise BackendError(
                f"'{self.source}->{self.target}' Argos modeli kurulu değil ve paket "
                f"indeksine ulaşılamadı ({exc}). İnternet bağlantısı olmadan ilk "
                "kurulum yapılamaz; modelin daha önce kurulmuş olması gerekir."
            ) from exc
        if not candidates:
            raise BackendError(
                f"Argos paket indeksinde {self.source}->{self.target} çevirisi yok. "
                f"--lang en kullan veya backend olarak ollama ayarla."
            )
        model = candidates[0]
        print(
            f"trp: '{model.from_name}' -> '{model.to_name}' modeli indiriliyor (tek seferlik)...",
            file=__import__("sys").stderr,
        )
        argos_package.install_from_path(model.download())

    def translate(self, text: str) -> str:
        result = self._translation.translate(text)
        if not result.strip():
            raise BackendError("argos boş çeviri döndürdü (metin çok kısa olabilir)")
        return result


class OllamaBackend:
    """Local Ollama server. Needs an installed model (see README). No placeholders: the
    model is instructed to leave code-like segments intact."""

    name = "ollama"
    needs_protection = False

    def __init__(
        self,
        source: str = "tr",
        target: str = "en",
        url: str = "http://localhost:11434",
        model: str = "qwen3:4b",
        timeout: float = 180.0,
        prompt_style: str = "auto",
    ):
        self.source = source
        self.target = target
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.prompt_style = self._resolve_prompt_style(prompt_style)

    def _resolve_prompt_style(self, requested: str) -> str:
        if requested in ("generic", "translategemma"):
            return requested
        if requested != "auto":
            raise BackendError(
                f"bilinmeyen ollama_prompt değeri: {requested!r} (auto | generic | translategemma)"
            )
        return "translategemma" if "translategemma" in self.model.lower() else "generic"

    def _messages(self, text: str) -> list[dict]:
        if self.prompt_style == "translategemma":
            src_name, src_code = _LANG_INFO.get(self.source, (self.source, self.source))
            tgt_name, tgt_code = _LANG_INFO.get(self.target, (self.target, self.target))
            prompt = _TRANSLATEGEMMA_TEMPLATE.format(
                src=src_name,
                src_code=src_code,
                tgt=tgt_name,
                tgt_code=tgt_code,
                text=text,
            )
            return [{"role": "user", "content": prompt}]
        return [
            {"role": "system", "content": self._system_prompt()},
            {"role": "user", "content": text},
        ]

    def _system_prompt(self) -> str:
        source_name = _LANG_INFO.get(self.source, (self.source, self.source))[0]
        target_name = _LANG_INFO.get(self.target, (self.target, self.target))[0]
        return (
            "You are a translation engine. Translate the user's text from "
            f"{source_name} to {target_name}. "
            "Rules:\n"
            "- Output ONLY the translated text; no preamble, no explanations.\n"
            "- Keep fenced code blocks, inline code, file paths, URLs, commands, "
            "CLI flags, identifiers and technical terms exactly as written.\n"
            "- Preserve line structure and every code segment.\n"
            "- Do not add or remove content."
        )

    def translate(self, text: str) -> str:
        payload = json.dumps(
            {
                "model": self.model,
                "stream": False,
                # Reasoning models (qwen3.x) think by default; unless disabled
                # they can burn the whole context on thought tokens and return
                # an empty content. Transitional outputs are still stripped
                # defensively in _clean_ollama_output.
                "think": False,
                "options": {"temperature": 0.1},
                "messages": [
                    {"role": "system", "content": self._system_prompt()},
                    {"role": "user", "content": text},
                ],
            }
        ).encode()
        request = urllib.request.Request(
            f"{self.url}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read())
        except urllib.error.URLError as exc:
            raise BackendError(
                f"ollama sunucusuna ulaşılamadı ({exc}). Ollama kurulu ve çalışıyor "
                f"mu? ('ollama list' ile model var mı kontrol et; paralel: "
                f"'ollama pull {self.model}')"
            ) from exc
        except (KeyError, json.JSONDecodeError) as exc:
            raise BackendError(f"ollama yanıtı beklenmedik biçimde: {exc}") from exc
        try:
            content = data["message"]["content"]
        except (KeyError, TypeError) as exc:
            raise BackendError(f"ollama yanıtında mesaj içeriği yok: {data!r}") from exc
        if data.get("done_reason") == "length":
            raise BackendError(
                "ollama cevabı context sınırına takıldı (done_reason=length). "
                f"Daha küçük prompt dene veya model için 'num_ctx' artır."
            )
        result = _clean_ollama_output(content)
        if not result:
            raise BackendError(
                "ollama boş çeviri döndürdü."
            )
        return result


_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S | re.I)
_OPEN_THINK_RE = re.compile(r"^\s*<think>.*?(?:</think>|$)", re.S | re.I)
_FENCE_RE = re.compile(r"^\s*```[a-zA-Z]*\n(.*?)\n```\s*$", re.S)
_PREAMBLE_RE = re.compile(
    r"^(?:here(?:'s| is) the translation(?: of .+?)?|ceviri|translation)\s*[:\-–]\s*",
    re.I,
)


def _clean_ollama_output(content: str) -> str:
    """Strip reasoning dumps, wrapping fences and 'Here is the translation:' noise."""
    content = _THINK_RE.sub("", content)
    content = _OPEN_THINK_RE.sub("", content)
    content = content.strip()
    fence = _FENCE_RE.match(content)
    if fence:
        content = fence.group(1).strip()
    content = _PREAMBLE_RE.sub("", content)
    return content.strip()
