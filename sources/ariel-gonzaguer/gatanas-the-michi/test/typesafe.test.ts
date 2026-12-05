/**
 * El juez System One, probado sin tocar el gateway.
 *
 * Los fixtures de respuesta son la forma EXACTA que devolvió Jev 1.14.0 por
 * el conector del Sprite (sondeada en vivo el 2026-11-28). La regla que
 * protege al gato: cualquier respuesta con forma rara es `null` y manda el
 * reflejo — jamás un cast a ciegas.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { Judge, jevCost, type JevResponse } from "../src/typesafe.js";
import { judgeWithJev, chooseGift } from "../src/diet.js";
import type { Prey, PreyCategory } from "../src/prey.js";
import type { FetchLike } from "../src/typesafe.js";

/** La presa canónica: como las que produce collect.ts. */
function prey(category: PreyCategory, title: string, evidence = "", sightings = 2): Prey {
  return {
    key: `${category}:${title}`,
    category,
    title,
    evidence,
    host: "this Sprite",
    sightings,
    firstSeenAt: new Date().toISOString(),
    lastSeenAt: new Date().toISOString(),
  };
}

/** Respuesta real de Jev (sonda en vivo) para una presa dudosa. */
const VERDICT_OK: JevResponse = {
  model: "jev-1.14.0",
  answers: {
    gift: { type: "choice", choice: "tofu", confidence: 0.9, probabilities: { gpu: 0.1, tofu: 0.9, leaf: 0.0 } },
    worth: { type: "noul", noul: 0.8 },
    danger: { type: "score", score: 1.2, confidence: 0.7 },
  },
  usage: { input_tokens: 500, output_tokens: 30 },
};

function fakeFetch(status: number, body: unknown, throws = false): FetchLike & { state: { calls: number } } {
  const state = { calls: 0 };
  const f = async (): Promise<{ status: number; json: () => Promise<unknown> }> => {
    state.calls++;
    if (throws) throw new Error("gateway down");
    return { status, json: async () => body };
  };
  return Object.assign(f, { state });
}

function judge(fetchImpl: FetchLike): Judge {
  return new Judge("https://gw.example", "conn-1", "jev-latest", 1000, () => {}, fetchImpl);
}

test("the judge parses the three primitives and prices the call (output tokens are free)", async () => {
  const f = fakeFetch(200, VERDICT_OK);
  const r = await judge(f).ask("state", { gift: { type: "noul", instructions: "x" } });
  assert.ok(r);
  assert.equal(r.model, "jev-1.14.0");
  const g = r.answers.gift;
  assert.ok(g && g.type === "choice" && g.choice === "tofu");
  assert.equal(jevCost(r), 500 * 42e-9);
  assert.ok(f.state.calls === 1);
});

test("a judge down, HTTP-erroring or nonsense NEVER crashes the cat: null and the reflex decides", async () => {
  assert.equal(await judge(fakeFetch(500, "boom")).ask("s", {}), null);
  assert.equal(await judge(fakeFetch(200, { answers: "not a map" })).ask("s", {}), null);
  assert.equal(await judge(fakeFetch(200, { model: "jev-1.14.0", answers: { gift: { type: "choice", choice: 7 } } })).ask("s", {}), null);
  assert.equal(await judge(fakeFetch(200, null, true)).ask("s", {}), null);
});

test("judgeWithJev maps the Choice into a verdict: confidence is the picked option's probability", async () => {
  const r = await judgeWithJev(judge(fakeFetch(200, VERDICT_OK)), { prey: prey("disk", "disk at 84.0%"), liveServices: 1, livesRemaining: 9 });
  assert.ok(r);
  assert.equal(r.verdict.kind, "tofu");
  assert.equal(r.verdict.confidence, 0.9);
  assert.match(r.verdict.reason, /System One/);
  assert.equal(r.tokens, 530);
  assert.ok(r.cost > 0 && r.cost < 0.001);
});

test("the Noul rules: not worth a gift → leaf; a leaf in danger → tofu", async () => {
  const notWorth = await judgeWithJev(
    judge(fakeFetch(200, { ...VERDICT_OK, answers: { ...VERDICT_OK.answers, worth: { type: "noul", noul: 0.1 } } })),
    { prey: prey("disk", "disk at 84.0%"), liveServices: 1, livesRemaining: 9 },
  );
  assert.ok(notWorth);
  assert.equal(notWorth.verdict.kind, "leaf");

  const inDanger = await judgeWithJev(
    judge(fakeFetch(200, { ...VERDICT_OK, answers: { ...VERDICT_OK.answers, gift: { type: "choice", choice: "leaf", confidence: 0.9, probabilities: { gpu: 0, tofu: 0, leaf: 1 } }, danger: { type: "score", score: 1.8 } } })),
    { prey: prey("disk", "disk at 70.0%"), liveServices: 1, livesRemaining: 9 },
  );
  assert.ok(inDanger);
  assert.equal(inDanger.verdict.kind, "tofu");
});

test("a choice outside the three gifts is rejected (never trusted blindly)", async () => {
  const weird = await judgeWithJev(
    judge(fakeFetch(200, { ...VERDICT_OK, answers: { ...VERDICT_OK.answers, gift: { type: "choice", choice: "gpü", confidence: 1, probabilities: { "gpü": 1 } } } })),
    { prey: prey("disk", "disk at 84.0%"), liveServices: 1, livesRemaining: 9 },
  );
  assert.equal(weird, null);
});

test("without a judge (null), the cat hunts in silence: null, no fetch", async () => {
  assert.equal(await judgeWithJev(null, { prey: prey("disk", "disk at 84.0%"), liveServices: 1, livesRemaining: 9 }), null);
});

test("the Jev verdict goes through chooseGift: rejections and lives still rule", async () => {
  const judged = await judgeWithJev(judge(fakeFetch(200, VERDICT_OK)), { prey: prey("disk", "disk at 84.0%"), liveServices: 1, livesRemaining: 9 });
  assert.ok(judged);
  // Tofu rechazado dos veces: pasa a hoja con la confianza castigada.
  const afterRejections = chooseGift(
    { prey: prey("disk", "disk at 84.0%"), liveServices: 1, livesRemaining: 9, rejectedKinds: ["tofu", "tofu"] },
    judged.verdict,
  );
  assert.equal(afterRejections.kind, "leaf");
  // 0.9 - 0.3 con coma flotante da 0.6000000000000001: margen, no igualdad.
  assert.ok(afterRejections.confidence < 0.65);
});
