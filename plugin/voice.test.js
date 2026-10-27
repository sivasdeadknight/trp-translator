// Copyright (C) 2026 Sivas
// SPDX-License-Identifier: GPL-3.0-or-later
// This file is part of trp. See COPYING for the full license text.

import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { chmod, mkdtemp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";

import {
  VOICE_IDLE,
  VOICE_RECORDING,
  VOICE_TRANSCRIBING,
  createVoiceController,
  insertTranslation,
} from "./voice.js";

async function fakeTrp(body) {
  const directory = await mkdtemp(path.join(tmpdir(), "trp-voice-test-"));
  const file = path.join(directory, "trp");
  await writeFile(file, `#!/bin/sh\n${body}\n`, "utf8");
  await chmod(file, 0o755);
  return file;
}

const successBody = [
  'echo "trp: kayıt hazır — konuş, bitirince Enter\'a bas." >&2',
  "read line",
  'echo "trp: yazıya çevriliyor..." >&2',
  'echo "trp: TR: merhaba" >&2',
  'echo "hello world"',
].join("\n");

test("start, stop, and insert: records then resolves with English", async () => {
  const trp = await fakeTrp(successBody);
  const states = [];
  const controller = createVoiceController({
    trpPath: trp,
    onState: (state) => states.push(state),
  });

  assert.equal(controller.start(), true);
  assert.equal(controller.state, VOICE_RECORDING);
  assert.equal(await controller.stop(), "hello world");
  assert.equal(controller.state, VOICE_IDLE);
  assert.deepEqual(states, [VOICE_RECORDING, VOICE_TRANSCRIBING, VOICE_IDLE]);
});

test("a second start is ignored while recording", async () => {
  const trp = await fakeTrp(successBody);
  const controller = createVoiceController({ trpPath: trp });

  assert.equal(controller.start(), true);
  assert.equal(controller.start(), false);
  assert.equal(await controller.stop(), "hello world");
  assert.equal(controller.start(), true);
  await controller.stop();
});

test("trp failures reject stop with the last stderr line", async () => {
  const trp = await fakeTrp(
    [
      "read line",
      'echo "trp: hata: ses kaydı alınamadı." >&2',
      "exit 1",
    ].join("\n"),
  );
  const errors = [];
  const controller = createVoiceController({ trpPath: trp, onError: (message) => errors.push(message) });

  controller.start();
  await assert.rejects(controller.stop(), /ses kaydı alınamadı/);
  assert.equal(controller.state, VOICE_IDLE);
  assert.deepEqual(errors, []);
});

test("a process that dies before stop reports through onError", async () => {
  const trp = await fakeTrp('echo "trp: hata: parecord bulunamadı." >&2\nexit 1');
  const reported = new Promise((resolve) => {
    const controller = createVoiceController({
      trpPath: trp,
      onError: resolve,
    });
    controller.start();
  });

  assert.match(String(await reported), /parecord bulunamadı/);
});

test("missing trp is reported and returns to idle", async () => {
  const reported = new Promise((resolve) => {
    const controller = createVoiceController({
      trpPath: "/nonexistent/trp-voice-test",
      onError: resolve,
    });
    controller.start();
  });

  assert.match(String(await reported), /trp bulunamadı/);
});

test("cancel rejects as cancelled and kills the recording", async () => {
  const marker = path.join(await mkdtemp(path.join(tmpdir(), "trp-voice-test-")), "late");
  const trp = await fakeTrp(
    [
      'echo "trp: kayıt hazır" >&2',
      "read line",
      "sleep 5",
      `touch "${marker}"`,
    ].join("\n"),
  );
  const controller = createVoiceController({ trpPath: trp });

  controller.start();
  const stopped = controller.stop();
  controller.cancel();
  await assert.rejects(stopped, (error) => error.cancelled === true);
  assert.equal(controller.state, VOICE_IDLE);
  await new Promise((resolve) => setTimeout(resolve, 250));
  await assert.rejects(import("node:fs/promises").then((fs) => fs.stat(marker)), /ENOENT/);
});

test("stop without a recording rejects cleanly", async () => {
  const controller = createVoiceController({ trpPath: "trp" });
  await assert.rejects(controller.stop(), /Kayıt yok/);
});

class FakeChild extends EventEmitter {
  constructor() {
    super();
    this.pid = 0; // skip process-group signalling in this lifecycle test
    this.stdin = Object.assign(new EventEmitter(), { write() {} });
    this.stdout = Object.assign(new EventEmitter(), { setEncoding() {} });
    this.stderr = Object.assign(new EventEmitter(), { setEncoding() {} });
  }

  kill() {}
}

test("a late event from a cancelled run cannot disturb the next recording", async () => {
  const children = [];
  const errors = [];
  const controller = createVoiceController({
    trpPath: "trp",
    onError: (message) => errors.push(message),
    spawn: () => {
      const child = new FakeChild();
      children.push(child);
      return child;
    },
  });

  assert.equal(controller.start(), true);
  const first = children[0];
  controller.cancel();
  assert.equal(controller.state, VOICE_IDLE);

  assert.equal(controller.start(), true);
  const second = children[1];
  first.emit("error", Object.assign(new Error("stale"), { code: "ENOENT" }));
  first.emit("close", null, "SIGTERM");

  assert.equal(controller.state, VOICE_RECORDING);
  assert.deepEqual(errors, []);
  assert.equal(controller.start(), false);

  const stopped = controller.stop();
  second.stdout.emit("data", "hello again");
  second.emit("close", 0, null);
  assert.equal(await stopped, "hello again");
  assert.equal(controller.state, VOICE_IDLE);
});

test("TRP_PATH supplies the executable only when trpPath is omitted", () => {
  const previous = process.env.TRP_PATH;
  process.env.TRP_PATH = "/opt/trp";
  try {
    assert.equal(createVoiceController().trpPath, "/opt/trp");
    assert.equal(createVoiceController({ trpPath: "/custom/trp" }).trpPath, "/custom/trp");
  } finally {
    if (previous === undefined) delete process.env.TRP_PATH;
    else process.env.TRP_PATH = previous;
  }
});

test("insertTranslation adds one space when continuing text", () => {
  const editor = {
    plainText: "fix",
    cursorOffset: 3,
    isDestroyed: false,
    inserted: undefined,
    insertText(text) {
      this.inserted = text;
    },
  };

  assert.equal(insertTranslation(editor, "the bug"), true);
  assert.equal(editor.inserted, " the bug");
});

test("insertTranslation inserts at the start without a prefix space", () => {
  const editor = {
    plainText: "fix the bug",
    cursorOffset: 0,
    isDestroyed: false,
    insertText(text) {
      this.inserted = text;
    },
  };

  assert.equal(insertTranslation(editor, "please"), true);
  assert.equal(editor.inserted, "please");
});

test("insertTranslation skips empty text and destroyed editors", () => {
  const editor = {
    plainText: "",
    cursorOffset: 0,
    isDestroyed: false,
    insertText() {
      throw new Error("must not insert");
    },
  };

  assert.equal(insertTranslation(editor, "  "), false);
  editor.isDestroyed = true;
  assert.equal(insertTranslation(editor, "merhaba"), false);
});
