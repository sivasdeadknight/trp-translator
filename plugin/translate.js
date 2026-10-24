// Copyright (C) 2026 Sivas
// SPDX-License-Identifier: GPL-3.0-or-later
// This file is part of trp. See COPYING for the full license text.

/**
 * Pure helpers for the trp OpenCode plugin: Turkish detection, mention
 * remapping, and the `trp --stdin` subprocess bridge.
 *
 * No OpenCode imports here, so this module is testable with plain Node.
 */

import { spawn } from "node:child_process";

const TR_CHARS = /[çğıöşüÇĞİÖŞÜ]/gu;

// Distinctly Turkish words: a single hit is enough (e.g. "session_move ekle").
const TR_STRONG =
  /(?<![\p{L}\p{N}_])(şu\p{L}*|bunu|şunu|şunları|bunları|şey\p{L}*|için|icin|değil|degil|nasıl|nasil|neden|niye|düzelt\p{L}*|duzelt\p{L}*|ekle\p{L}*|kaldır\p{L}*|kaldir\p{L}*|güncelle\p{L}*|guncelle\p{L}*|çalıştır\p{L}*|calistir\p{L}*|koştur\p{L}*|kostur\p{L}*|lütfen|lutfen|lazım|lazim|gerek\p{L}*|yok|yapma|göster\p{L}*|goster\p{L}*)(?![\p{L}\p{N}_])/iu;

// Ambiguous or common words: two hits are needed. Ambiguous English tech
// words (test, commit, branch, build) are deliberately absent.
const TR_WEAK =
  /(?<![\p{L}\p{N}_])(bir|bu|ile|ama|çok|cok|daha|hata\p{L}*|dosya\p{L}*|kod\p{L}*|modül\p{L}*|modul\p{L}*|fonksiyon\p{L}*|satır\p{L}*|satir\p{L}*|incele\p{L}*|kullan\p{L}*|yap\p{L}*|bak\p{L}*|kontrol\p{L}*)(?![\p{L}\p{N}_])/giu;

// If the user is explicitly asking for a translation, the Turkish text is
// probably the *payload*, not the instruction. Let the model see it as-is.
const TRANSLATION_INTENT = /(?<![\p{L}\p{N}_])(çevir\p{L}*|translate\p{L}*|translation)(?![\p{L}\p{N}_])/iu;

/** Remove code, URLs and inline code so they cannot influence detection. */
export function proseOnly(text) {
  return String(text)
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`[^`\n]*`/g, " ")
    .replace(/https?:\/\/\S+/g, " ");
}

/**
 * Heuristic Turkish detection.
 *
 * Turkish-specific letters are a strong signal, but a single `ş` inside an
 * otherwise English prompt (e.g. a quoted error string) must not flip it.
 * Therefore: one distinctly Turkish word, or two weaker/ambiguous Turkish
 * word hits, or enough Turkish characters relative to all letters. Absence
 * of all three means "leave it alone".
 */
export function looksTurkish(text) {
  const prose = proseOnly(text);
  if (!prose.trim()) return false;
  if (TRANSLATION_INTENT.test(prose)) return false;

  if (TR_STRONG.test(prose)) return true;
  const weakHits = prose.match(TR_WEAK)?.length ?? 0;
  if (weakHits >= 2) return true;

  const letters = prose.replace(/[^\p{L}]/gu, "");
  if (!letters) return false;
  const trChars = prose.match(TR_CHARS)?.length ?? 0;
  return trChars > 0 && trChars / letters.length >= 0.06;
}

/** Update mention offsets after the text changed, dropping stale mentions. */
export function remapMentions(text, items) {
  if (!Array.isArray(items)) return items;
  const used = new Set();
  return items.map((item) => {
    const mention = item?.mention;
    if (!mention || typeof mention.text !== "string" || !mention.text) return item;

    let index = text.indexOf(mention.text);
    while (index !== -1 && used.has(index)) {
      index = text.indexOf(mention.text, index + 1);
    }
    if (index === -1) {
      const { mention: _stale, ...rest } = item;
      return rest;
    }
    used.add(index);
    return {
      ...item,
      mention: { start: index, end: index + mention.text.length, text: mention.text },
    };
  });
}

/** Translate a prompt and carry its attachments across the rewrite. */
export async function translatePromptParts(prompt, options) {
  const translated = await runTrp(prompt.text, options);
  return {
    ...prompt,
    text: translated,
    files: remapMentions(translated, prompt.files),
    agents: remapMentions(translated, prompt.agents),
    skills: remapMentions(translated, prompt.skills),
  };
}

/**
 * Run `trp --stdin` and return its stdout. Rejects on non-zero exit,
 * empty output, spawn failure, or timeout.
 */
export function runTrp(text, options = {}) {
  const {
    trpPath = "trp",
    target = "en",
    backend = "",
    timeoutMs = 60_000,
  } = options;

  const args = ["--stdin"];
  if (target) args.push("--lang", String(target));
  if (backend) args.push("--backend", String(backend));

  return new Promise((resolve, reject) => {
    const child = spawn(trpPath, args, {
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
    });

    let stdout = "";
    let stderr = "";
    let settled = false;
    const finish = (fn, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      fn(value);
    };
    const timer = setTimeout(() => {
      child.kill("SIGKILL");
      finish(reject, new Error(`trp timed out after ${timeoutMs}ms`));
    }, timeoutMs);

    child.on("error", (error) => {
      finish(reject, new Error(`could not start '${trpPath}': ${error.message}`));
    });
    child.stdout.setEncoding("utf8");
    child.stderr.setEncoding("utf8");
    child.stdout.on("data", (chunk) => {
      stdout += chunk;
    });
    child.stderr.on("data", (chunk) => {
      stderr += chunk;
    });
    child.on("close", (code) => {
      const output = stdout.trim();
      if (code === 0 && output) {
        finish(resolve, output);
        return;
      }
      const detail = stderr.trim() || `exit code ${code}`;
      finish(reject, new Error(`trp failed: ${detail}`));
    });
    // The child can exit before consuming stdin; EPIPE is normal then.
    child.stdin.on("error", () => {});
    child.stdin.end(text);
  });
}
