// Copyright (C) 2026 Sivas
// SPDX-License-Identifier: GPL-3.0-or-later
// This file is part of trp. See COPYING for the full license text.

import assert from "node:assert/strict";
import { chmod, mkdtemp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import plugin from "./index.js";

/** Minimal fake OpenCode context: only what the plugin touches. */
function fakeContext(options = {}) {
  const hooks = new Map();
  const commands = [];
  const prompts = [];
  const storage = new Map();

  return {
    options,
    storage: {
      get: async (key) => storage.get(key),
      set: async (key, value) => {
        storage.set(key, value);
      },
    },
    session: {
      hook: async (name, callback) => {
        hooks.set(name, callback);
      },
      prompt: async (input) => {
        prompts.push(input);
      },
    },
    command: {
      transform: async (callback) => {
        callback({ add: (definition) => commands.push(definition) });
      },
    },
    _storage: storage,
    _hooks: hooks,
    _commands: commands,
    _prompts: prompts,
  };
}

async function fakeTrp(output = "Translated prompt.") {
  const dir = await mkdtemp(join(tmpdir(), "trp-plugin-"));
  const path = join(dir, "fake-trp.js");
  await writeFile(
    path,
    `#!/usr/bin/env node\nlet data = "";\nprocess.stdin.on("data", (c) => (data += c));\nprocess.stdin.on("end", () => process.stdout.write(${JSON.stringify(output)}));\n`,
  );
  await chmod(path, 0o755);
  return path;
}

async function setup(options) {
  const ctx = fakeContext(options);
  await plugin.setup(ctx);
  return ctx;
}

test("setup registers the prompt hook and three commands", async () => {
  const ctx = await setup({ trpPath: await fakeTrp() });
  assert.equal(typeof ctx._hooks.get("prompt"), "function");
  assert.deepEqual(
    ctx._commands.map((command) => command.name).sort(),
    ["tr", "tr-off", "tr-on"],
  );
});

test("prompt hook translates Turkish and marks the admission", async () => {
  const ctx = await setup({ trpPath: await fakeTrp("Fix this bug.") });
  const event = { prompt: { text: "Şu bugı düzelt." }, metadata: undefined };
  await ctx._hooks.get("prompt")(event);

  assert.equal(event.prompt.text, "Fix this bug.");
  assert.equal(event.metadata.trp, "translated");
});

test("prompt hook leaves English prompts untouched", async () => {
  const ctx = await setup({ trpPath: await fakeTrp("unused") });
  const event = { prompt: { text: "Fix this bug." }, metadata: undefined };
  await ctx._hooks.get("prompt")(event);

  assert.equal(event.prompt.text, "Fix this bug.");
  assert.equal(event.metadata, undefined);
});

test("metadata marker prevents double translation from /tr", async () => {
  const ctx = await setup({ trpPath: await fakeTrp("unused") });
  const event = {
    prompt: { text: "Bu zaten çevrildi." },
    metadata: { trp: "translated" },
  };
  await ctx._hooks.get("prompt")(event);

  assert.equal(event.prompt.text, "Bu zaten çevrildi.");
});

test("leading backslash bypasses auto translation", async () => {
  const ctx = await setup({ trpPath: await fakeTrp("unused") });
  const event = { prompt: { text: "\\ Şu metni aynen gönder." }, metadata: undefined };
  await ctx._hooks.get("prompt")(event);

  assert.equal(event.prompt.text, "Şu metni aynen gönder.");
});

test("/tr command translates and submits with the marker", async () => {
  const ctx = await setup({ trpPath: await fakeTrp("Fix this bug.") });
  const command = ctx._commands.find((entry) => entry.name === "tr");
  await command.execute({
    sessionID: "ses_test",
    prompt: { text: "Şu bugı düzelt.", metadata: { other: "kept" } },
    delivery: "steer",
  });

  assert.equal(ctx._prompts.length, 1);
  assert.equal(ctx._prompts[0].text, "Fix this bug.");
  assert.equal(ctx._prompts[0].sessionID, "ses_test");
  assert.deepEqual(ctx._prompts[0].metadata, { other: "kept", trp: "translated" });
});

test("/tr-off and /tr-on control auto mode for the location", async () => {
  const ctx = await setup({ trpPath: await fakeTrp("Fix this bug.") });
  const off = ctx._commands.find((entry) => entry.name === "tr-off");
  const on = ctx._commands.find((entry) => entry.name === "tr-on");
  const hook = ctx._hooks.get("prompt");

  await off.execute({ sessionID: "ses_test", prompt: { text: "" }, delivery: "steer" });
  assert.equal(ctx._storage.get("auto"), false);
  const skipped = { prompt: { text: "Şu bugı düzelt." }, metadata: undefined };
  await hook(skipped);
  assert.equal(skipped.prompt.text, "Şu bugı düzelt.");

  await on.execute({ sessionID: "ses_test", prompt: { text: "" }, delivery: "steer" });
  assert.equal(ctx._storage.get("auto"), true);
  const translated = { prompt: { text: "Şu bugı düzelt." }, metadata: undefined };
  await hook(translated);
  assert.equal(translated.prompt.text, "Fix this bug.");
});

test("hook fails open when trp cannot run", async () => {
  const ctx = await setup({ trpPath: "/definitely/not/trp", timeoutMs: 2_000 });
  const event = { prompt: { text: "Şu bugı düzelt." }, metadata: undefined };
  await ctx._hooks.get("prompt")(event);

  assert.equal(event.prompt.text, "Şu bugı düzelt.");
  assert.equal(event.metadata, undefined);
});

test("/tr fails open when trp cannot run", async () => {
  const ctx = await setup({ trpPath: "/definitely/not/trp", timeoutMs: 2_000 });
  const command = ctx._commands.find((entry) => entry.name === "tr");
  await command.execute({
    sessionID: "ses_test",
    prompt: { text: "Şu bugı düzelt." },
    delivery: "queue",
  });

  assert.equal(ctx._prompts.length, 1);
  assert.equal(ctx._prompts[0].text, "Şu bugı düzelt.");
  assert.equal(ctx._prompts[0].delivery, "queue");
});
