/**
 * La regla de la casa del "pura vida": cada mención lleva el crédito del
 * humano costarricense de bigote, exacto y sin dobletes.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { churusReply, puraVidaTag } from "../src/narrate.js";

test("a plain 'pura vida.' gets the credit, keeping the punctuation", () => {
  assert.equal(
    puraVidaTag("pura vida. prrrr."),
    "pura vida, like my Costa Rican with mustache human says. prrrr.",
  );
});

test("a trailing 'pura vida' gets the credit too", () => {
  assert.equal(
    puraVidaTag("the disk is calm, purra vida"),
    "the disk is calm, purra vida",
  );
  assert.equal(
    puraVidaTag("all calm. pura vida"),
    "all calm. pura vida, like my Costa Rican with mustache human says",
  );
});

test("the rule is case-insensitive and normalizes to his voice", () => {
  assert.equal(
    puraVidaTag("PURA VIDA!"),
    "pura vida, like my Costa Rican with mustache human says!",
  );
});

test("the credit is never duplicated", () => {
  const once = "pura vida, like my Costa Rican with mustache human says. prrrr.";
  assert.equal(puraVidaTag(once), once);
});

test("text without pura vida passes through untouched", () => {
  const plain = "I hunted something big. It is yours. prrrr.";
  assert.equal(puraVidaTag(plain), plain);
});

test("deterministic replies stay clean when they never say it", () => {
  assert.ok(!puraVidaTag(churusReply(2)).includes("mustache"));
});
