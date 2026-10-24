// Copyright (C) 2026 Sivas
// SPDX-License-Identifier: GPL-3.0-or-later
// This file is part of trp. See COPYING for the full license text.

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  looksTurkish,
  proseOnly,
  remapMentions,
  runTrp,
} from "./translate.js";

test("detects Turkish instructions", () => {
  assert.equal(looksTurkish("Şu bugı düzelt ve testleri koştur."), true);
  assert.equal(looksTurkish("src/trp/cli.py dosyasındaki hatayı incele"), true);
  assert.equal(looksTurkish("session_move fonksiyonunu ekle"), true);
  assert.equal(looksTurkish("session_move ekle"), true);
  assert.equal(looksTurkish("Bunu yap"), true);
  assert.equal(looksTurkish("bu kodu duzelt"), true);
});

test("leaves English prompts alone", () => {
  assert.equal(looksTurkish("Fix this bug and run the tests."), false);
  assert.equal(looksTurkish("Refactor the auth middleware"), false);
  assert.equal(looksTurkish("session_move is missing, add it"), false);
});

test("does not translate when translation is the request", () => {
  assert.equal(looksTurkish("Bu Türkçe metni İngilizceye çevir: merhaba dünya"), false);
  assert.equal(looksTurkish("Translate this Turkish text into English"), false);
  assert.equal(looksTurkish("şunu çevirir misin: bu kodu düzelt"), false);
});

test("ignores Turkish inside code snippets", () => {
  assert.equal(looksTurkish("`şu bugı düzelt`"), false);
  assert.equal(looksTurkish("```\nşu bugı düzelt\n```"), false);
});

test("a single Turkish char in an English prompt is not enough", () => {
  assert.equal(looksTurkish("Find the 'Hata oluştu' string and replace it"), false);
});

test("proseOnly strips fences, inline code and URLs", () => {
  const cleaned = proseOnly("a ```py\nşu\n``` b `çalıştır` https://x.dev/şu c");
  assert.equal(cleaned.includes("şu"), false);
  assert.equal(cleaned.includes("çalıştır"), false);
  assert.equal(cleaned.includes("https://"), false);
  assert.match(cleaned, /\ba\b/);
});

test("remapMentions updates offsets after translation", () => {
  const translated = "Fix the bug in @src/auth.ts before running tests.";
  const files = [
    {
      uri: "file:///project/src/auth.ts",
      mention: { start: 0, end: 15, text: "@src/auth.ts" },
    },
  ];
  const [file] = remapMentions(translated, files);
  assert.equal(file.uri, "file:///project/src/auth.ts");
  assert.equal(file.mention.start, translated.indexOf("@src/auth.ts"));
  assert.equal(file.mention.end, translated.indexOf("@src/auth.ts") + "@src/auth.ts".length);
});

test("remapMentions drops a mention the translator destroyed but keeps the file", () => {
  const [file] = remapMentions("The path changed completely.", [
    { uri: "file:///a.ts", mention: { start: 0, end: 8, text: "@a.ts" } },
  ]);
  assert.equal(file.uri, "file:///a.ts");
  assert.equal("mention" in file, false);
});

test("remapMentions handles duplicate mention text without colliding", () => {
  const translated = "@a.ts and @a.ts";
  const files = remapMentions(translated, [
    { uri: "file:///a.ts", mention: { start: 0, end: 5, text: "@a.ts" } },
    { uri: "file:///b.ts", mention: { start: 20, end: 25, text: "@a.ts" } },
  ]);
  assert.equal(files[0].mention.start, 0);
  assert.equal(files[1].mention.start, 10);
});

test("runTrp rejects a missing binary instead of hanging", async () => {
  await assert.rejects(
    () => runTrp("merhaba", { trpPath: "/definitely/not/trp", timeoutMs: 2_000 }),
    /could not start/,
  );
});
