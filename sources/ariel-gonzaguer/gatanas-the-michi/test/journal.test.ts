/**
 * El diario de guardia: append/recent contra un archivo real en un
 * directorio temporal, y el formato de la línea de ronda.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { promises as fs } from "node:fs";
import os from "node:os";
import path from "node:path";
import { Journal, journalLine } from "../src/journal.js";

test("the journal keeps its lines and returns the newest first", async () => {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), "gatanas-journal-"));
  const journal = new Journal(path.join(dir, "journal.txt"), () => "2026-11-27T03:00:00Z");
  await journal.append("night 1 — the beginning.");
  await journal.append("night 2 — still superior leaf.");
  await journal.append("night 3 — gerald confirmed dead.");
  const entries = await journal.recent(2);
  assert.equal(entries.length, 2);
  assert.equal(entries[0]!.line, "night 3 — gerald confirmed dead.");
  assert.equal(entries[0]!.at, "2026-11-27T03:00:00Z");
  assert.equal(entries[1]!.line, "night 2 — still superior leaf.");
  // Y el archivo existe de verdad en el disco del Sprite.
  const raw = await fs.readFile(path.join(dir, "journal.txt"), "utf8");
  assert.match(raw, /night 1/);
});

test("an unfounded journal reads as empty, not as a crash", async () => {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), "gatanas-journal-"));
  const journal = new Journal(path.join(dir, "nada.txt"));
  assert.deepEqual(await journal.recent(5), []);
});

test("journalLine files the watch with a rotating quip", () => {
  const a = journalLine(1, 3, 1);
  assert.equal(a, "night 1 — 3 findings in the dark, 1 brought home. port 22 knocked. nobody was home.");
  const b = journalLine(2, 0, 0);
  assert.equal(b, "night 2 — 0 findings in the dark, 0 brought home. gerald is still dead. good.");
  // El quip rota determinista: la noche 7 repite el de la noche 1.
  assert.match(journalLine(7, 1, 1), /port 22 knocked/);
});
