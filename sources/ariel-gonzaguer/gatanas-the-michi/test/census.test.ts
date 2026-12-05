/**
 * El padrón de procesos: parseo honesto de un ps de verdad (o de uno falso
 * con la misma forma). Sin números inventados.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { formatUp, parsePs } from "../src/census.js";

test("parsePs counts the house: elder, zombies, total", () => {
  const out = [
    "      1  345600 Ss   systemd",
    "     42      60 Zs   xdg-open",
    "      7   86400 Ss   cron",
    "    119       5 S    node /home/sprite/gatanas/dist/main.js",
  ].join("\n");
  const c = parsePs(out);
  assert.equal(c.total, 4);
  assert.equal(c.zombies, 1);
  assert.equal(c.elder?.pid, "1");
  assert.equal(c.elder?.comm, "systemd");
  assert.equal(c.elder?.up, "4 days");
});

test("an empty house reads as empty", () => {
  const c = parsePs("   \n  ");
  assert.equal(c.total, 0);
  assert.equal(c.zombies, 0);
  assert.equal(c.elder, null);
});

test("formatUp speaks human", () => {
  assert.equal(formatUp(59), "59 s");
  assert.equal(formatUp(60), "1 min");
  assert.equal(formatUp(5400), "1 h");
  assert.equal(formatUp(345600), "4 days");
  assert.equal(formatUp(86400), "1 day");
});
