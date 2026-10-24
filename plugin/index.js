// Copyright (C) 2026 Sivas
// SPDX-License-Identifier: GPL-3.0-or-later
// This file is part of trp. See COPYING for the full license text.

/**
 * trp — OpenCode plugin.
 *
 * 1. Prompt hook: translates Turkish prompts to English before admission.
 * 2. /tr command: force a translation for one prompt.
 * 3. /tr-on, /tr-off: toggle automatic mode for this location.
 *
 * The plugin shells out to `trp --stdin`, so protection, backend choice,
 * fallback and configuration stay in one tested place (the Python CLI).
 * On any failure the original prompt is sent untouched — never block the
 * user's prompt because translation is unavailable.
 */

import { looksTurkish, translatePromptParts } from "./translate.js";

const DEFAULTS = {
  auto: true,
  target: "en",
  backend: "",
  trpPath: "trp",
  timeoutMs: 60_000,
  debug: false,
};

function positiveInt(value, fallback, min, max) {
  const n = Number(value);
  if (!Number.isFinite(n)) return fallback;
  return Math.min(Math.max(Math.trunc(n), min), max);
}

export default {
  id: "trp",
  async setup(ctx) {
    const options = { ...DEFAULTS, ...(ctx.options ?? {}) };
    const config = {
      trpPath: String(options.trpPath || DEFAULTS.trpPath),
      target: String(options.target || DEFAULTS.target),
      backend: options.backend ? String(options.backend) : "",
      timeoutMs: positiveInt(options.timeoutMs, DEFAULTS.timeoutMs, 5_000, 300_000),
    };
    const debug = options.debug === true;
    const log = (...args) => {
      if (debug) console.error("[trp]", ...args);
    };

    async function autoEnabled() {
      const stored = await ctx.storage.get("auto");
      if (typeof stored === "boolean") return stored;
      return options.auto !== false;
    }

    await ctx.session.hook("prompt", async (event) => {
      try {
        // /tr already translated this prompt and marked it; don't translate twice.
        if (event.metadata?.trp === "translated") return;

        const original = event.prompt?.text ?? "";
        if (!original.trim()) return;

        // Leading backslash is the explicit "send as-is" escape hatch.
        if (original.startsWith("\\")) {
          event.prompt.text = original.slice(1).replace(/^\s+/, "");
          return;
        }

        if (!(await autoEnabled())) return;
        if (!looksTurkish(original)) return;

        const translated = await translatePromptParts(event.prompt, config);
        event.prompt.text = translated.text;
        event.prompt.files = translated.files;
        event.prompt.agents = translated.agents;
        event.prompt.skills = translated.skills;
        event.metadata = { ...(event.metadata ?? {}), trp: "translated" };
        log(`translated ${original.length} -> ${translated.text.length} chars`);
      } catch (error) {
        // Fail open: the user's prompt is more important than the translation.
        console.error("[trp] translation failed, sending original prompt:", error?.message ?? error);
      }
    });

    await ctx.command.transform((editor) => {
      editor.add({
        name: "tr",
        description: "Translate the prompt to the configured language, then send it",
        execute: async ({ sessionID, prompt, delivery }) => {
          const text = prompt?.text?.trim() ?? "";
          if (!text) return;
          try {
            const translated = await translatePromptParts(prompt, config);
            await ctx.session.prompt({
              ...prompt,
              ...translated,
              sessionID,
              delivery,
              metadata: { ...(prompt.metadata ?? {}), trp: "translated" },
            });
            log(`/tr translated ${text.length} -> ${translated.text.length} chars`);
          } catch (error) {
            console.error("[trp] /tr failed, sending original prompt:", error?.message ?? error);
            await ctx.session.prompt({ ...prompt, sessionID, delivery });
          }
        },
      });

      editor.add({
        name: "tr-off",
        description: "Disable automatic Turkish prompt translation for this location",
        execute: async () => {
          await ctx.storage.set("auto", false);
        },
      });

      editor.add({
        name: "tr-on",
        description: "Enable automatic Turkish prompt translation for this location",
        execute: async () => {
          await ctx.storage.set("auto", true);
        },
      });
    });
  },
};
