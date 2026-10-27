// Copyright (C) 2026 Sivas
// SPDX-License-Identifier: GPL-3.0-or-later
// This file is part of trp. See COPYING for the full license text.

/**
 * Voice input controller for the OpenCode TUI plugin.
 *
 * The controller owns the active `trp --voice` process. It records while the
 * child waits on stdin, stops by writing a newline, and resolves with the
 * English translation that `trp` prints to stdout. Transcription, protection
 * and translation therefore stay in the Python CLI.
 *
 * This module deliberately has no Solid or OpenTUI imports so it can be tested
 * with plain Node.
 */

import { spawn as nodeSpawn } from "node:child_process";

export const VOICE_IDLE = "idle";
export const VOICE_RECORDING = "recording";
export const VOICE_TRANSCRIBING = "transcribing";

const MAX_ERROR_CHARS = 400;
const KILL_GRACE_MS = 2000;

export class VoiceError extends Error {
  constructor(message, options = {}) {
    super(message);
    this.name = "VoiceError";
    this.cancelled = Boolean(options.cancelled);
  }
}

function short(text) {
  const value = String(text ?? "").replace(/\s+/g, " ").trim();
  return value.length > MAX_ERROR_CHARS ? `${value.slice(0, MAX_ERROR_CHARS - 1)}…` : value;
}

function lastDetail(stderr) {
  const lines = String(stderr ?? "")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  return short(lines.at(-1) ?? "");
}

function exitMessage(code, signal, stderr) {
  const detail = lastDetail(stderr);
  if (detail) return detail.replace(/^trp:\s*/, "");
  if (signal) return `trp ${signal} ile kapandı.`;
  if (typeof code === "number") return `trp ${code} çıkış koduyla kapandı.`;
  return "trp beklenmedik şekilde kapandı.";
}

/**
 * Insert a translation at the editor cursor.
 *
 * Returns false when the editor is gone, the text is empty, or OpenTUI throws
 * while inserting. One leading space is added when the cursor sits directly
 * after a non-space character, so dictation can continue an existing sentence.
 */
export function insertTranslation(editor, text) {
  const value = String(text ?? "").trim();
  if (!value || !editor || editor.isDestroyed) return false;

  try {
    const existing = typeof editor.plainText === "string" ? editor.plainText : "";
    const offset =
      typeof editor.cursorOffset === "number" ? Math.max(0, Math.min(editor.cursorOffset, existing.length)) : existing.length;
    const before = existing.slice(0, offset);
    const prefix = before.length > 0 && !/\s$/.test(before) ? " " : "";
    editor.insertText(prefix + value);
    return true;
  } catch {
    return false;
  }
}

/**
 * @param {object} [options]
 * @param {string} [options.trpPath] `trp` executable (defaults to TRP_PATH or PATH lookup).
 * @param {string} [options.cwd]
 * @param {NodeJS.ProcessEnv} [options.env]
 * @param {typeof nodeSpawn} [options.spawn] Injectable for tests.
 * @param {(state: string) => void} [options.onState]
 * @param {(message: string) => void} [options.onError] Async failures while recording.
 */
export function createVoiceController(options = {}) {
  const spawn = options.spawn ?? nodeSpawn;
  const trpPath = options.trpPath || process.env.TRP_PATH || "trp";
  const onState = options.onState ?? (() => {});
  const onError = options.onError ?? (() => {});

  let state = VOICE_IDLE;
  let current;
  let disposed = false;

  function setState(next) {
    state = next;
    if (!disposed) onState(next);
  }

  /**
   * One `trp --voice` run. A cancelled process can close after the user has
   * already started the next recording, so every value here belongs to the
   * run rather than to the controller.
   */
  function createSession() {
    const session = {
      child: undefined,
      completion: undefined,
      resolve: undefined,
      reject: undefined,
      settled: false,
      stopRequested: false,
      cancelled: false,
      stdout: "",
      stderr: "",
      killTimer: undefined,
    };
    session.completion = new Promise((resolve, reject) => {
      session.resolve = resolve;
      session.reject = reject;
    });
    // start() may be used without stop(); an async spawn failure must not
    // surface as an unhandled rejection.
    session.completion.catch(() => {});
    return session;
  }

  function settle(session, kind, value) {
    if (session.settled) return;
    session.settled = true;
    if (kind === "resolve") session.resolve(value);
    else session.reject(value);
  }

  function cleanup(session) {
    if (session.killTimer) {
      clearTimeout(session.killTimer);
      session.killTimer = undefined;
    }
    session.child = undefined;
    if (current === session) current = undefined;
  }

  function failWhileRecording(session, message) {
    const active = current === session;
    settle(session, "reject", new VoiceError(message));
    cleanup(session);
    if (!active) return;
    setState(VOICE_IDLE);
    if (!disposed) onError(message);
  }

  function handleClose(session, code, signal) {
    const active = current === session;
    if (session.settled) {
      cleanup(session);
      return;
    }

    const text = session.stdout.trim();
    if (session.cancelled) {
      settle(session, "reject", new VoiceError("Kayıt iptal edildi.", { cancelled: true }));
      cleanup(session);
      if (active) setState(VOICE_IDLE);
      return;
    }
    if (code === 0 && text) {
      settle(session, "resolve", text);
      cleanup(session);
      if (active) setState(VOICE_IDLE);
      return;
    }

    const message = exitMessage(code, signal, session.stderr);
    settle(session, "reject", new VoiceError(message));
    cleanup(session);
    if (active) {
      setState(VOICE_IDLE);
      if (!session.stopRequested && !disposed) onError(message);
    }
  }

  function killTree(session) {
    const proc = session.child;
    if (!proc?.pid) return;
    try {
      if (globalThis.process.platform === "win32") proc.kill("SIGTERM");
      else globalThis.process.kill(-proc.pid, "SIGTERM");
    } catch {
      try {
        proc.kill("SIGTERM");
      } catch {
        // Already gone.
      }
    }
    session.killTimer = setTimeout(() => {
      try {
        globalThis.process.kill(-proc.pid, "SIGKILL");
      } catch {
        // Already gone.
      }
    }, KILL_GRACE_MS);
    session.killTimer.unref?.();
  }

  function start() {
    if (disposed || state !== VOICE_IDLE || current) return false;

    const session = createSession();
    current = session;

    let proc;
    try {
      proc = spawn(trpPath, ["--voice"], {
        stdio: ["pipe", "pipe", "pipe"],
        detached: globalThis.process.platform !== "win32",
        cwd: options.cwd,
        env: options.env ?? globalThis.process.env,
      });
    } catch (error) {
      const message = short(error?.message ?? error);
      settle(session, "reject", new VoiceError(message));
      current = undefined;
      if (!disposed) onError(message);
      return false;
    }

    session.child = proc;
    setState(VOICE_RECORDING);

    proc.stdout?.setEncoding("utf8");
    proc.stderr?.setEncoding("utf8");
    proc.stdout?.on("data", (chunk) => {
      session.stdout += chunk;
    });
    proc.stderr?.on("data", (chunk) => {
      session.stderr += chunk;
    });
    proc.stdin?.on("error", () => {
      // EPIPE when the child exits before the stop newline is written.
    });
    proc.on("error", (error) => {
      if (session.settled) return;
      const message =
        error?.code === "ENOENT"
          ? `trp bulunamadı: ${trpPath}`
          : `trp başlatılamadı: ${short(error?.message ?? error)}`;
      if (session.stopRequested) {
        const active = current === session;
        settle(session, "reject", new VoiceError(message));
        cleanup(session);
        if (active) setState(VOICE_IDLE);
      } else {
        failWhileRecording(session, message);
      }
    });
    proc.on("close", (code, signal) => handleClose(session, code, signal));
    return true;
  }

  function stop() {
    const session = current;
    if (!session?.child) {
      return Promise.reject(new VoiceError("Kayıt yok."));
    }
    if (!session.stopRequested) {
      session.stopRequested = true;
      setState(VOICE_TRANSCRIBING);
      try {
        session.child.stdin?.write("\n");
      } catch {
        // The close handler reports the real failure.
      }
    }
    return session.completion;
  }

  function cancel() {
    const session = current;
    if (!session?.child) {
      if (state !== VOICE_IDLE) setState(VOICE_IDLE);
      return;
    }
    session.cancelled = true;
    session.stopRequested = true;
    settle(session, "reject", new VoiceError("Kayıt iptal edildi.", { cancelled: true }));
    // The old close handler must not touch a recording started from here.
    current = undefined;
    killTree(session);
    setState(VOICE_IDLE);
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    cancel();
  }

  return {
    start,
    stop,
    cancel,
    dispose,
    get state() {
      return state;
    },
    get trpPath() {
      return trpPath;
    },
  };
}
