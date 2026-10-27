# Copyright (C) 2026 Sivas
# SPDX-License-Identifier: GPL-3.0-or-later
# This file is part of trp. See COPYING for the full license text.

"""trp CLI — Turkish -> English prompt translator for OpenCode.

Examples:
    trp "şu bugı düzelt, testleri koştur"
    echo "çok satırlı prompt" | trp --stdin
    trp --run "auth.ts dosyasındaki token hatasını incele ve düzelt"
    trp --backend ollama --lang en "..."
    trp --voice                      # konuş, Enter ile durdur
    trp --voice --seconds 8          # 8 saniye kaydet
    trp --voice-file kayit.wav       # var olan kaydı yazıya çevir
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from . import __version__
from .backends import BackendError
from .config import Config, ConfigError
from .pipeline import build_backend, translate_prompt
from .voice import VoiceError, record_audio, transcribe_audio


def _positive_seconds(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("sayı olmalı") from exc
    if seconds <= 0:
        raise argparse.ArgumentTypeError("sıfırdan büyük olmalı")
    return seconds


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trp",
        description="Türkçe prompt'u yerel/açık kaynak çeviriyle İngilizce'ye çevirir "
        "(varsayılan: argos, offline). Kod/dosya/identifier segmentleri korunur.",
    )
    parser.add_argument("prompt", nargs="*", help="Türkçe prompt ('-' veya --stdin ile stdin)")
    parser.add_argument("--stdin", action="store_true", help="Prompt'u stdin'den oku")
    parser.add_argument("--backend", choices=("argos", "ollama"), help="Varsayılan: config.backend")
    parser.add_argument("--lang", help=f"Hedef dil (varsayılan: {Config.target})")
    parser.add_argument(
        "--run",
        action="store_true",
        help="Çeviriden sonra `opencode run <EN>` çalıştır (stdout opencode'a geçer)",
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        help="Kod/identifier koruması olmadan çevir (hata ayıklama için)",
    )
    parser.add_argument(
        "--voice",
        action="store_true",
        help="Mikrofonu kaydet, Türkçe yazıya çevir, sonra İngilizce'ye çevir",
    )
    parser.add_argument(
        "--voice-file",
        metavar="PATH",
        help="Kayıt yerine var olan ses dosyasını yazıya çevir",
    )
    parser.add_argument(
        "--seconds",
        type=_positive_seconds,
        metavar="N",
        help="Kayıt süresi (saniye); vermezsen Enter ile durdurulur",
    )
    parser.add_argument(
        "--voice-model",
        metavar="NAME",
        help="faster-whisper modeli (varsayılan: config.voice_model)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _translate(text: str, config: Config, args: argparse.Namespace) -> tuple[str, list[int]] | None:
    """Try the configured backend, then the fallback. Returns None after printing errors."""
    names = [args.backend or config.backend]
    if config.fallback and config.fallback not in names:
        names.append(config.fallback)
    errors: list[str] = []
    for name in names:
        try:
            backend = build_backend(name, config)
            if args.raw:
                return backend.translate(text), []
            return translate_prompt(text, backend)
        except BackendError as exc:
            errors.append(f"[{name}] {exc}")
    for message in errors:
        print(f"trp: hata {message}", file=sys.stderr)
    return None


def _voice_text(args: argparse.Namespace, config: Config) -> str:
    """Record (or read) audio and return the Turkish transcript."""
    options = {
        "model_name": config.voice_model,
        "language": config.voice_language,
        "device": config.voice_device,
        "compute_type": config.voice_compute_type,
        "initial_prompt": config.voice_prompt,
    }
    if args.voice_file:
        audio_path = Path(args.voice_file).expanduser()
        print(
            f"trp: {audio_path.name} yazıya çevriliyor (Whisper {config.voice_model})...",
            file=sys.stderr,
        )
        transcript = transcribe_audio(audio_path, **options)
    else:
        with tempfile.TemporaryDirectory(prefix="trp-voice-") as tmp:
            audio_path = Path(tmp) / "prompt.wav"
            record_audio(audio_path, seconds=args.seconds, device=config.voice_mic)
            print(
                f"trp: yazıya çevriliyor (Whisper {config.voice_model})...",
                file=sys.stderr,
            )
            transcript = transcribe_audio(audio_path, **options)
    print(f"trp: TR: {transcript}", file=sys.stderr)
    return transcript


def _translate_and_print(text: str, config: Config, args: argparse.Namespace) -> int:
    """Translate, report lost protected segments, then print or run the result."""
    try:
        result = _translate(text, config, args)
    except Exception as exc:  # noqa: BLE001 — CLI boundary: let nothing traceback at the user
        print(f"trp: beklenmeyen hata: {exc}", file=sys.stderr)
        return 1
    if result is None:
        return 1
    english, lost = result

    if lost:
        print(
            f"trp: uyarı: {len(lost)} korumalı segment çeviride kayboldu, "
            "sonunda [untranslated segments] bloğuna eklendi.",
            file=sys.stderr,
        )

    if args.run:
        print(f"trp: EN: {english}", file=sys.stderr)
        try:
            os.execvp("opencode", ["opencode", "run", english])
        except FileNotFoundError as exc:
            print(f"trp: hata: opencode bulunamadı ({exc}).", file=sys.stderr)
            print(english)  # en azından çeviriyi kaybetme
            return 1
        return 0

    print(english)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    try:
        config = Config.load()
        if args.lang:
            config.target = args.lang
        if args.voice_model:
            config.voice_model = args.voice_model
    except ConfigError as exc:
        print(f"trp: hata: {exc}", file=sys.stderr)
        return 1

    voice_mode = bool(args.voice or args.voice_file or args.seconds is not None)
    if voice_mode:
        if args.voice_file and args.seconds is not None:
            print(
                "trp: hata: --seconds yalnızca kayıtla kullanılır; --voice-file ile birlikte verilemez.",
                file=sys.stderr,
            )
            return 2
        if args.stdin or args.prompt:
            print(
                "trp: hata: ses modunda ayrıca prompt veya --stdin verilemez.",
                file=sys.stderr,
            )
            return 2
        try:
            text = _voice_text(args, config)
        except VoiceError as exc:
            print(f"trp: hata: {exc}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("trp: kayıt iptal edildi.", file=sys.stderr)
            return 130
        return _translate_and_print(text, config, args)

    if args.stdin:
        stdin_text = sys.stdin.read().strip("\n")
    else:
        stdin_text = ""
    manual = " ".join(args.prompt).strip()
    if manual == "-":
        manual = stdin_text
        stdin_text = ""
    text = "\n".join(p for p in (stdin_text, manual) if p).strip()
    if not text:
        print("trp: boş prompt. Kullanım: trp \"Türkçe metin\"  veya  echo metin | trp --stdin", file=sys.stderr)
        return 2

    return _translate_and_print(text, config, args)


if __name__ == "__main__":
    raise SystemExit(main())
