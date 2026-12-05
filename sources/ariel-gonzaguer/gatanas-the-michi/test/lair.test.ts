/**
 * La guarida y el servidor, probados contra un acta real en un directorio
 * temporal y un puerto efímero.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { promises as fs } from "node:fs";
import os from "node:os";
import path from "node:path";
import type { AddressInfo } from "node:net";
import { CAT_TAXES, createServer } from "../src/lair-server.js";
import { lairHtml } from "../src/lair.js";
import { loadConfig } from "../src/config.js";
import { NineLives } from "../src/lives.js";
import { Memory } from "../src/memory.js";
import type { Scheduler } from "../src/scheduler.js";
import { Wallet } from "../src/wallet.js";

async function boot(overrides: Partial<Parameters<typeof createServer>[0]> = {}) {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), "gatanas-srv-"));
  const cfg = loadConfig({ home: dir, lives: 9 });
  const memory = new Memory(path.join(dir, "memory.json"), "Gatanás The Michi");
  await memory.load();
  memory.addGift({
    id: "g1",
    kind: "gpu",
    preyKey: "k",
    preyTitle: "disk at 96.0%",
    narration: "Brought you a GPU. prrrr.",
    advice: "Clean /tmp.",
    huntNotes: "",
    tokens: 0,
    host: "this Sprite",
    at: new Date().toISOString(),
  });
  memory.setOpinion({
    quote: "My opinion of my human: I brought them 1 valuable thing. They do fine, even if they don't give me churus for it.",
    ts: new Date().toISOString(),
    tokens: 0,
  });
  await memory.save();
  const wallet = new Wallet(cfg, memory);
  const lives = new NineLives(cfg, memory, null);
  const fakeScheduler = {
    isAlive: () => true,
    inRestoration: false,
    huntNow: async () => ({ ran: true, gifts: [], found: 0, tokens: 0, usd: 0, patrols: [] }),
    performRevival: async () => "I threw myself",
  } as unknown as Scheduler;
  const server = createServer({
    cfg,
    memory,
    voice: null as never,
    wallet,
    scheduler: fakeScheduler,
    lives,
    huntAvailable: async () => true,
    nowIso: () => new Date().toISOString(),
    ...overrides,
  });
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  const port = (server.address() as AddressInfo).port;
  return { base: `http://127.0.0.1:${port}`, server, memory };
}

test("the lair is served at / and shows the gift", async () => {
  const { base, server } = await boot();
  try {
    const res = await fetch(`${base}/`);
    const html = await res.text();
    assert.equal(res.status, 200);
    assert.match(html, /Gatanás The Michi/);
    assert.match(html, /A GPU/);
    assert.match(html, /Clean \/tmp/);
    assert.match(html, /I brought them 1 valuable thing/);
    // The <h2> already announces the opinion; the quote must not repeat the prefix.
    assert.ok(!html.includes("My opinion of my human:"));
    assert.equal(res.headers.get("x-frame-options"), "DENY");
  } finally {
    server.close();
  }
});

test("/api/status and /api/purr answer with JSON", async () => {
  const { base, server, memory } = await boot();
  try {
    const st = (await (await fetch(`${base}/api/status`)).json()) as { gifts: number };
    assert.equal(st.gifts, 1);
    const purr = (await (
      await fetch(`${base}/api/purr`, { method: "POST" })
    ).json()) as { purrs: number; reply: string };
    assert.equal(purr.purrs, 1);
    assert.match(purr.reply, /Prrrr/);
    assert.equal(memory.state.purrs, 1);
  } finally {
    server.close();
  }
});

test("the lair is served at / and /guarida, with chat feedback, churus and how-it-works", async () => {
  const { base, server } = await boot();
  try {
    for (const ruta of ["/", "/guarida"]) {
      const res = await fetch(`${base}${ruta}`);
      const html = await res.text();
      assert.equal(res.status, 200);
      assert.match(html, /the lair of gifts/);
      assert.match(html, /You're looking at my lair/);
      assert.match(html, /Gatanás is thinking about what to meow back/);
      assert.match(html, /Give churu/);
      assert.match(html, /How does this site work\?/);
      assert.match(html, /aria-live="polite"/);
      // Contrato de accesibilidad (WCAG 2.2 AA).
      assert.match(html, /class="skip"/);
      assert.match(html, /role="log"/);
      assert.match(html, /id="bubble" aria-hidden="true"/);
      assert.match(html, /class="note"/);
      assert.match(html, /id="paws" aria-hidden="true"/);
      assert.match(html, /id="facts" aria-hidden="true"/);
      assert.ok(!html.includes('id="whispers"'));
      assert.ok(!html.includes('@keyframes sweep'));
      assert.ok(!html.includes('repeating-linear-gradient'));
      assert.match(html, /id="announcer" role="status"/);
      assert.match(html, /<button class="catface" type="button"/);
      // el text-align:center por defecto de <button> descentraba cada línea del ASCII
      assert.match(html, /\.catface\{[^}]*text-align:left/);
      assert.ok(html.includes('<pre class="art" aria-hidden="true">'));
      assert.ok(!html.includes('<div class="catface"'));
    }
  } finally {
    server.close();
  }
});

test("POST /api/churus increments the counter with different reactions", async () => {
  const { base, server, memory } = await boot();
  try {
    const r1 = (await (await fetch(`${base}/api/churus`, { method: "POST" })).json()) as {
      churus: number;
      reply: string;
    };
    const r2 = (await (await fetch(`${base}/api/churus`, { method: "POST" })).json()) as {
      churus: number;
      reply: string;
    };
    assert.equal(r1.churus, 1);
    assert.equal(r2.churus, 2);
    assert.match(r1.reply, /prrrr|miau/);
    assert.notEqual(r1.reply, r2.reply);
    assert.equal(memory.state.churus, 2);
    const st = (await (await fetch(`${base}/api/status`)).json()) as { churus: number };
    assert.equal(st.churus, 2);
  } finally {
    server.close();
  }
});

test("a body over 64 KiB gets a 413, not a 500", async () => {
  const { base, server } = await boot();
  try {
    const res = await fetch(`${base}/api/chat`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ message: "x".repeat(70 * 1024) }),
    });
    assert.equal(res.status, 413);
  } finally {
    server.close();
  }
});

test("the figures update live over SSE", async () => {
  const { base, server, memory } = await boot();
  try {
    const controller = new AbortController();
    const res = await fetch(`${base}/api/live`, { signal: controller.signal });
    assert.equal(res.status, 200);
    assert.match(res.headers.get("content-type") ?? "", /text\/event-stream/);
    const reader = res.body!.getReader();
    // El primer evento trae el estado inicial.
    const first = new TextDecoder().decode((await reader.read()).value);
    assert.match(first, /data: \{/);
    assert.match(first, /"purrs":0/);
    // Un churu de otra persona debe empujarse solo por el canal.
    const next = reader.read();
    await fetch(`${base}/api/churus`, { method: "POST" });
    const text = new TextDecoder().decode((await next).value ?? new Uint8Array());
    assert.match(text, /"churus":1/);
    assert.match(text, /fed the cat a churu/);
    assert.equal(memory.state.churus, 1);
    controller.abort();
  } finally {
    server.close();
  }
});

test("an unknown route gets his opinion: HTML for browsers, JSON for the API", async () => {
  const { base, server } = await boot();
  try {
    const page = await fetch(`${base}/no-existe`);
    assert.equal(page.status, 404);
    assert.match(page.headers.get("content-type") ?? "", /text\/html/);
    assert.match(await page.text(), /aged into existing/);
    const api = await fetch(`${base}/api/no-existe`);
    assert.equal(api.status, 404);
    assert.match(((await api.json()) as { reply: string }).reply, /miau/);
    const method = await fetch(`${base}/definitely-not-here`, { method: "DELETE" });
    assert.equal(method.status, 404);
    assert.match(((await method.json()) as { reply: string }).reply, /miau/);
  } finally {
    server.close();
  }
});

test("every response pays the cat tax (X-Cat-Tax header)", async () => {
  const { base, server } = await boot();
  try {
    for (const ruta of ["/api/status", "/", "/robots.txt", "/no-existe"]) {
      const res = await fetch(`${base}${ruta}`);
      const tax = res.headers.get("x-cat-tax");
      assert.ok(tax && tax.length > 0, `sin impuesto en ${ruta}`);
      assert.ok(CAT_TAXES.includes(tax as (typeof CAT_TAXES)[number]), `impuesto desconocido: ${tax}`);
    }
  } finally {
    server.close();
  }
});

test("robots.txt is his door policy", async () => {
  const { base, server } = await boot();
  try {
    const res = await fetch(`${base}/robots.txt`);
    const body = await res.text();
    assert.equal(res.status, 200);
    assert.match(body, /Disallow: \/api\//);
    assert.match(body, /Disallow: \/tofu/);
    assert.match(body, /the tofu is aging/);
  } finally {
    server.close();
  }
});

test("429 comes with a nap notice (Retry-After)", async () => {
  const { base, server } = await boot();
  try {
    let last: Response | null = null;
    for (let i = 0; i < 21; i++) {
      last = await fetch(`${base}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: "meow" }),
      });
      // Drenar el cuerpo para no acumular sockets.
      await last.text();
    }
    assert.equal(last!.status, 429);
    assert.equal(last!.headers.get("retry-after"), "45");
    assert.match(((await (await fetch(`${base}/api/chat`, { method: "POST", body: "x" })).json()) as { reply: string }).reply, /not a chatbot/i);
  } finally {
    server.close();
  }
});

test("the census and the journal answer with real-shaped data", async () => {
  const { base, server } = await boot({
    census: async () => ({ total: 84, zombies: 1, elder: { pid: "1", comm: "systemd", up: "4 days" } }),
    journal: {
      append: async () => {},
      recent: async () => [
        { at: "2026-11-27T03:00:00Z", line: "night 5 — 3 findings in the dark, 1 brought home. the leaf remains superior." },
      ],
    } as never,
  });
  try {
    const c = (await (await fetch(`${base}/api/census`)).json()) as { total: number; zombies: number; elder: { comm: string } | null };
    assert.equal(c.total, 84);
    assert.equal(c.zombies, 1);
    assert.equal(c.elder?.comm, "systemd");
    const j = (await (await fetch(`${base}/api/journal`)).json()) as { entries: { line: string }[] };
    assert.match(j.entries[0]!.line, /night 5/);
    // Y la página los exhibe en su escritorio de papel.
    const page = await fetch(`${base}/`);
    const html = await page.text();
    assert.match(html, /The paperwork/);
    assert.match(html, /84 processes in the house/);
    assert.match(html, /gerald, resting/);
    assert.match(html, /the elder: systemd, up 4 days/);
    assert.match(html, /night 5/);
  } finally {
    server.close();
  }
});

test("the lair HTML-escapes the narration (no injection from the model)", () => {
  const html = lairHtml({
    name: "Gatanás",
    alive: true,
    awake: true,
    lastWatchAt: null,
    voiceOk: true,
    lives: 9,
    purrDrought: 0,
    routine: { patrolSec: 900 },
    census: null,
    journal: [],
    now: new Date().toISOString(),
    memory: {
      schema: 1,
      createdAt: new Date().toISOString(),
      name: "Gatanás",
      gifts: [
        {
          id: "x",
          kind: "gpu",
          preyKey: "k",
          preyTitle: "<script>alert(1)</script>",
          narration: "<img src=x onerror=alert(1)>",
          advice: "<b>bolita</b>",
          huntNotes: "",
          tokens: 0,
          host: "h",
          at: new Date().toISOString(),
        },
      ],
      livesRemaining: 9,
      lifeEvents: [],
      checkpoints: [],
      purrs: 0,
      lastPurrAt: null,
      churus: 0,
      lastChurusAt: null,
      hunts: 0,
      lastHuntAt: null,
      lastHuntFound: 0,
      watches: 0,
      lastWatchAt: null,
      humanTitles: [],
      opinion: null,
      tokensByDay: {},
      usdByDay: {},
      spentUsd: 0,
      giftedKeys: {},
    },
  });
  assert.ok(!html.includes("<script>alert(1)</script>"));
  assert.ok(!html.includes("<img src=x"));
  assert.match(html, /&lt;script&gt;/);
});

test("the paperwork section files routine, census, lives and the journal", () => {
  const memory = {
    schema: 1 as const,
    createdAt: new Date().toISOString(),
    name: "Gatanás",
    gifts: [
      {
        id: "g-pv",
        kind: "gpu" as const,
        preyKey: "k",
        preyTitle: "/tmp",
        narration: "Small hours work, pura vida. I leave you a GPU.",
        advice: "a",
        huntNotes: "",
        tokens: 0,
        host: "h",
        at: new Date().toISOString(),
      },
    ],
    livesRemaining: 7,
    lifeEvents: [
      { kind: "restored" as const, id: "cp1", at: new Date().toISOString(), reason: "test", checkpointIds: ["cp1"], kills: 0, name: "the leaf incident" },
      { kind: "sacrificed" as const, id: "lost-1", at: new Date().toISOString(), reason: "knocked the mug", kills: 0, name: "the churus flood" },
    ],
    checkpoints: [],
    purrs: 0,
    lastPurrAt: null,
    churus: 0,
    lastChurusAt: null,
    hunts: 12,
    lastHuntAt: null,
    lastHuntFound: 0,
    watches: 0,
    lastWatchAt: null,
    humanTitles: [],
    opinion: { quote: "My opinion of my human: affection and mess can coexist in one human, pura vida.", ts: new Date().toISOString() },
    tokensByDay: {},
    usdByDay: {},
    spentUsd: 0,
    giftedKeys: {},
  };
  const html = lairHtml({
    name: "Gatanás",
    alive: true,
    awake: false, // dormido: la burbuja debe soñar con la presa real
    lastWatchAt: null,
    voiceOk: true,
    lives: 7,
    purrDrought: 0,
    routine: { patrolSec: 900 },
    census: { total: 84, zombies: 1, elder: { pid: "1", comm: "systemd", up: "4 days" } },
    journal: [
      { at: "2026-11-27T03:00:00Z", line: "night 12 — 4 findings in the dark, 2 brought home. port 22 knocked. nobody was home." },
    ],
    now: new Date().toISOString(),
    memory,
  });
  assert.match(html, /The paperwork/);
  assert.match(html, /patrol every 15 min/);
  assert.match(html, /84 processes in the house/);
  assert.match(html, /1 zombie \(gerald, resting\)/);
  assert.match(html, /the elder: systemd, up 4 days/);
  assert.match(html, /lives spent — 2: “the leaf incident”, “the churus flood”/);
  assert.match(html, /last watch: “night 12/);
  // La regla de la casa, aplicada EN el render: los textos guardados antes de
  // la regla (opinión y narraciones del acta) salen acreditados igual.
  assert.match(html, /coexist in one human, pura vida, like my Costa Rican with mustache human says\./);
  assert.match(html, /Small hours work, pura vida, like my Costa Rican with mustache human says\./);
  // El ticker arranca con el crédito: el primer thought de toda visita.
  assert.match(html, /let th=thoughts\.findIndex/);
  // ticker + opinión + narración + og:description: ninguna mención pelada.
  assert.ok((html.match(/mustache human says/g) ?? []).length >= 4, "ticker + opinión + narración + og:description");
  assert.ok(!/pura vida\.(?!like)/.test(html.replace(/pura vida, like my Costa Rican with mustache human says\./g, "")), "no queda ningún 'pura vida.' sin crédito");
  // Las burbujas de pensamiento: reemplazan los trastos dibujados. La capa
  // muda inyecta los facts (JSON), etiquetados por tema y firmados por el
  // dueño; los cuatro temas presentes en la página (dentro del JS).
  assert.match(html, /id="facts" aria-hidden="true"/);
  assert.match(html, /const FACTS=\[/);
  assert.match(html, /spawnFact\(\)/);
  for (const topic of ["fermented tofu fact", "a Costa Rica fact", "about my human", "a Fly.io fact"]) {
    assert.ok(html.includes(topic), topic);
  }
  // Los sueños: dormido, la burbuja sueña con la presa real de la noche.
  assert.match(html, /dreaming of the GPU\. it has more pins in there\./);
  // Sin censo (ps mordido), el escritorio lo dice sin inventarse números.
  const htmlNoCensus = lairHtml({
    name: "Gatanás",
    alive: true,
    awake: true,
    lastWatchAt: null,
    voiceOk: true,
    lives: 9,
    purrDrought: 0,
    routine: { patrolSec: 45 },
    census: null,
    journal: [],
    now: new Date().toISOString(),
    memory: { ...memory, lifeEvents: [] },
  });
  assert.match(htmlNoCensus, /census — the census taker was bitten/);
  assert.match(htmlNoCensus, /patrol every 45 s/);
  assert.match(htmlNoCensus, /lives spent — none\. all nine accounted for\./);
  assert.match(htmlNoCensus, /the first entry lands after tonight's patrol\./);
});
