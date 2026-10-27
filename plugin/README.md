# trp OpenCode plugin

OpenCode V2 plugin that translates Turkish prompts to English **before they
reach the model**. It shells out to the `trp` CLI, so the protection layer,
backend choice, fallback and config stay in one tested place.

## What it does

- **Automatic mode**: every prompt that looks Turkish is translated during
  prompt admission. The model (and the persisted session history) sees English.
- **`/tr <text>`**: force translation for one prompt, regardless of detection.
- **`/tr-off` / `/tr-on`**: toggle automatic mode for the current location
  (stored with the plugin's OpenCode storage).
- **`\` prefix**: send a prompt exactly as written, skipping auto translation
  (the leading backslash is stripped). Useful when Turkish text is *data*
  rather than instructions — e.g. `\ Şu hatayı ara: "Hata oluştu"`.
- **TUI microphone**: a `mic` control at the right end of the prompt footer
  records Turkish speech locally and inserts the English translation at the
  prompt cursor.
- On any translation error the original prompt is sent untouched. The plugin
  never blocks a prompt because `trp`/Ollama is unavailable.

## Install

The plugin lives in this repository. Add its directory to your **global**
`~/.config/opencode/opencode.json`:

```jsonc
{
  "plugins": [
    {
      "package": "/home/sivasdeadknight/dev/Opencode/TRanslator/plugin",
      "options": {
        "auto": true,
        "target": "en",
        "trpPath": "/home/sivasdeadknight/.local/bin/trp",
        "timeoutMs": 60000
      }
    }
  ]
}
```

Restart OpenCode after changing the config. The plugin is loaded automatically
from the directory (no build step, no npm install).

## Voice input in the TUI

The `./tui` export adds a `mic` control to the right end of the prompt footer.
Click it, or press `<leader>v` (`ctrl+x v` by default), to start recording;
click again or press the same key to stop, transcribe, translate and insert
the English text at the prompt cursor. While recording the control shows
`● rec`; `Escape` cancels the recording and kills the recorder. `… en` means
Whisper is working. The translation is inserted as ordinary prompt text, so
review it and press `Enter` to submit.

Recording, transcription and translation stay inside `trp --voice`; the TUI
plugin only spawns and stops that process. Audio never leaves the machine.

Requirements:

- `trp` installed with the voice extra:
  `uv tool install --force --editable '.[voice]'`
- `parecord` from PulseAudio/PipeWire (`pulseaudio-utils` on Debian/Ubuntu)
- a configured microphone; `voice_mic` in the `trp` config selects a source
- first use downloads the Whisper model (`large-v3-turbo`, ~1.6 GB) to the
  Hugging Face cache

### TUI options

When the TUI part is auto-loaded from the server plugin inventory (the normal
setup), OpenCode does not pass `opencode.json` options to it. Put TUI options
in `~/.config/opencode/cli.json`; the server entry stays in `opencode.json`:

```json
{
  "plugins": [
    {
      "package": "/path/to/TRanslator/plugin",
      "options": {
        "trpPath": "/home/you/.local/bin/trp",
        "voiceKeybind": "<leader>v"
      }
    }
  ]
}
```

| Option | Default | Meaning |
|---|---|---|
| `trpPath` | `TRP_PATH` or `"trp"` | `trp` executable for the TUI voice process |
| `voiceKeybind` | `"<leader>v"` | Start/stop voice recording |

If `trp` is on `PATH` and the default key is fine, no `cli.json` entry is
needed. The `TRP_PATH` environment variable is used when `trpPath` is unset.
The inserted text is already English, so the server-side auto translation
leaves it alone.

## Options

| Option | Default | Meaning |
|---|---|---|
| `auto` | `true` | Auto-translate detected Turkish prompts |
| `target` | `"en"` | Passed to `trp --lang` (`en`, `zh`, ...) |
| `backend` | `""` | Optional `trp --backend` override (`argos` / `ollama`) |
| `trpPath` | `"trp"` | Absolute path recommended for GUI/desktop launches |
| `timeoutMs` | `60000` | Hard timeout; the prompt is sent untranslated on expiry |
| `debug` | `false` | Log translation sizes to stderr |

## Detection

`looksTurkish()` removes fenced code, inline code and URLs first, then:

- skips prompts that ask for a translation (`çevir`, `translate`, ...),
- accepts two or more distinctly Turkish word hits, or
- accepts when Turkish-specific letters (`çğıöşü`) are at least 6% of letters.

English prompts with one quoted Turkish word are therefore left alone. The
heuristic is intentionally conservative; `/tr` is the escape hatch when it
misses, `\` when it over-triggers.

## Mentions

`@file`, agent and skill mentions are remapped after the text is rewritten. If
the translator drops a mention's text entirely, the attachment is kept but its
stale `mention` range is removed (the file remains attached; only the inline
highlight is lost). Code paths inside mentions are usually preserved by `trp`'s
protection layer.

## Notes and limits

- The original Turkish prompt is **not stored**; the canonical admitted prompt
  is English. Use `\` if you need the exact text preserved.
- Auto mode is per location; `/tr-off` in one project does not affect another.
- `trp` must be runnable by the OpenCode process. Prefer an absolute
  `trpPath`; the default `"trp"` relies on `PATH`.
- If `trp` fails (Ollama down and no Argos fallback), the prompt goes through
  in Turkish and the error is logged to stderr.
- The server part has no npm dependencies and is plain ESM JavaScript. The TUI
  part is TSX and uses OpenCode's runtime modules, so neither needs a build
  step or `npm install`.

## License

Copyright (C) 2026 Sivas.

This plugin is part of trp and is licensed under the GNU General Public
License, version 3 or later (`GPL-3.0-or-later`). See [`../COPYING`](../COPYING)
for the full license text.

## Test

```bash
node --test plugin/*.test.js
```

These tests cover detection, mention remapping, the fail-open subprocess
path, and the TUI voice controller (start/stop/cancel, missing binary, and
insertion spacing). They do not require Ollama, a microphone, or a Whisper
model.
