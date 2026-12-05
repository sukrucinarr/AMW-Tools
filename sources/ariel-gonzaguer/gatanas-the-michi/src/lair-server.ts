/**
 * La guarida y la charla: el servidor HTTP del gato.
 *
 * Es un `http` de la librería estándar en el puerto que el proxy del Sprite
 * enruta a su URL HTTPS. Rutas:
 *
 *   GET  /                 la guarida (página completa; alias: /lair y /guarida)
 *   GET  /api/status       estado del gato en JSON
 *   GET  /api/gifts        los regalos de la guarida
 *   GET  /api/lives        vidas y checkpoints
 *   GET  /api/live         canal SSE: los contadores y la guarida, en vivo
 *   POST /api/chat         hablarle al gato { message }
 *   POST /api/purr         acariciarlo
 *   POST /api/churus       darle un churu
 *   POST /api/hunt         mandarlo a cazar ahora
 *   POST /api/revive       tirarse de la mesa y revivir
 *
 * Límites de golpes para que un bot no le arruine el día al gato.
 */
import { createServer as createHttpServer } from "node:http";
import type { ServerResponse, IncomingMessage, Server } from "node:http";
import path from "node:path";
import { lairHtml, type LairSnapshot } from "./lair.js";
import type { Census } from "./census.js";
import { realCensus } from "./census.js";
import { speak } from "./chat.js";
import { churusReply } from "./narrate.js";
import type { GatanasConfig } from "./config.js";
import type { NineLives } from "./lives.js";
import { Journal, type JournalEntry } from "./journal.js";
import type { Memory } from "./memory.js";
import type { Scheduler } from "./scheduler.js";
import type { Voice } from "./habitat.js";
import type { Wallet } from "./wallet.js";

export interface ServerDeps {
  cfg: GatanasConfig;
  memory: Memory;
  voice: Voice;
  wallet: Wallet;
  scheduler: Scheduler;
  lives: NineLives;
  huntAvailable: () => Promise<boolean>;
  /** El diario de guardia; por defecto vive junto al acta. */
  journal?: Journal;
  /** El censo; inyectable para pruebas. Por defecto, un ps de verdad. */
  census?: () => Promise<Census>;
  nowIso: () => string;
}

const SECURITY_HEADERS = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "X-Frame-Options": "DENY",
  "Content-Security-Policy":
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
};

function json(res: ServerResponse, status: number, body: unknown, extra: Record<string, string> = {}): void {
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
    ...extra,
    ...SECURITY_HEADERS,
  });
  res.end(JSON.stringify(body));
}

/**
 * El impuesto de gato: toda respuesta de esta casa lo paga. Es una cabecera,
 * no un formulario; el gato cobra rápido.
 */
export const CAT_TAXES = [
  "prrrr",
  "no refunds",
  "the tofu is aging",
  "wednesday, probably",
  "he saw that",
  "miau, with intent",
  "the leaf remains superior",
  "this response was guarded",
] as const;

function catTax(): string {
  return CAT_TAXES[Math.floor(Math.random() * CAT_TAXES.length)]!;
}

/** La página 404: el gato opina de tu URL. El pre va alineado a la izquierda. */
function notFoundHtml(): string {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>404 · the lair</title>
<style>html{background:#f4ead3;color:#332617}body{margin:0;min-height:100vh;display:grid;place-items:center;font:16px/1.6 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}main{max-width:560px;padding:24px;text-align:center}pre{text-align:left;font-size:34px;line-height:1.25;color:#6f5d44;width:fit-content;margin:0 auto 8px}.eye{color:#a34a15}h1{font-size:1.5rem;margin:.4em 0}a{color:#4e6e41}</style>
</head>
<body>
<main>
<pre aria-hidden="true"> /\\_/\\
( <span class="eye">o.O</span> )
 &gt; ^ &lt;</pre>
<h1>404 — nothing here</h1>
<p>This page does not exist. Unlike the tofu, it cannot be aged into existing.</p>
<p><a href="/">back to the lair</a></p>
</main>
</body>
</html>`;
}

async function readBody(req: IncomingMessage, limit = 64 * 1024): Promise<string> {
  return new Promise((resolve, reject) => {
    let size = 0;
    let tooBig = false;
    const chunks: Buffer[] = [];
    req.on("data", (c: Buffer) => {
      size += c.length;
      if (size > limit) {
        // Se deja de retener el cuerpo pero se sigue drenando la conexión,
        // para poder responder 413 de verdad en vez de cortar el socket.
        // Salvo abuso claro (>4× el tope): ahí el socket se corta y punto,
        // que un slowloris no nos coma los file descriptors.
        tooBig = true;
        chunks.length = 0;
        if (size > limit * 4) {
          req.destroy();
          const err = new Error("demasiado grande") as Error & { statusCode?: number };
          err.statusCode = 413;
          reject(err);
        }
        return;
      }
      chunks.push(c);
    });
    req.on("end", () => {
      if (tooBig) {
        const err = new Error("demasiado grande") as Error & { statusCode?: number };
        err.statusCode = 413;
        reject(err);
        return;
      }
      resolve(Buffer.concat(chunks).toString("utf8"));
    });
    req.on("error", reject);
  });
}

/** Limitador: n golpes por minuto. Un gato aguanta poco tráfico. */
function limiter(maxPerMinute: number): () => boolean {
  const hits: number[] = [];
  return () => {
    const now = Date.now();
    while (hits.length && now - hits[0]! > 60_000) hits.shift();
    if (hits.length >= maxPerMinute) return false;
    hits.push(now);
    return true;
  };
}

export function createServer(deps: ServerDeps): Server {
  const chatLimit = limiter(20);
  const purrLimit = limiter(30);
  const churusLimit = limiter(30);
  const huntLimit = limiter(3);
  const lifeLimit = limiter(3);

  // El diario por defecto vive junto al acta; el censo se mide de verdad y
  // se recuerda un minuto: el padrón no cambia tan rápido como para acosar a ps.
  const journal = deps.journal ?? new Journal(path.join(deps.cfg.home, "journal.txt"), deps.nowIso);
  const census = deps.census ?? realCensus;
  let censusCache: { at: number; data: Census } | null = null;
  async function censusNow(): Promise<Census> {
    if (censusCache && Date.now() - censusCache.at < 60_000) return censusCache.data;
    const data = await census();
    censusCache = { at: Date.now(), data };
    return data;
  }

  // --- El canal vivo (SSE) -------------------------------------------------
  // Cada visitante de la guarida se suscribe a GET /api/live. Cuando el acta
  // cambia (mimos, churus, cacerías, vidas, opinión), el servidor empuja el
  // nuevo estado: quien mira la página ve los números saltar en vivo.
  const sseClients = new Set<ServerResponse>();
  type LiveState = {
    lives: number;
    purrs: number;
    churus: number;
    hunts: number;
    gpu: number;
    tofu: number;
    leaf: number;
    top: string;
    op: string;
    note?: string;
  };
  let prev: LiveState | null = null;

  function liveState(): LiveState {
    const m = deps.memory.state;
    const living = m.gifts.filter((g) => !g.rejected);
    return {
      lives: m.livesRemaining,
      purrs: m.purrs,
      churus: m.churus,
      hunts: m.hunts,
      gpu: living.filter((g) => g.kind === "gpu").length,
      tofu: living.filter((g) => g.kind === "tofu").length,
      leaf: living.filter((g) => g.kind === "leaf").length,
      top: living[0]?.id ?? "",
      op: m.opinion?.ts ?? "",
    };
  }

  function broadcastLive(note?: string): void {
    const p = liveState();
    const changed =
      !prev ||
      prev.lives !== p.lives ||
      prev.purrs !== p.purrs ||
      prev.churus !== p.churus ||
      prev.hunts !== p.hunts ||
      prev.gpu !== p.gpu ||
      prev.tofu !== p.tofu ||
      prev.leaf !== p.leaf ||
      prev.top !== p.top ||
      prev.op !== p.op;
    if (!note && !changed) return;
    if (note) {
      p.note = note;
    } else if (changed && prev) {
      // El cambio lo detectó el sondeo: el gato traduce qué pasó.
      if (p.hunts > prev.hunts) p.note = "a hunt round ended in the dark.";
      else if (p.top && p.top !== prev.top) p.note = "a gift just landed in the lair.";
      else if (p.op && p.op !== prev.op) p.note = "the cat has a new opinion of you.";
    }
    prev = p;
    const frame = `data: ${JSON.stringify(p)}\n\n`;
    for (const client of sseClients) {
      if (client.writableEnded || client.destroyed) continue;
      // Contrapresión: si el buffer del vecino no drena, se va.
      if (!client.write(frame)) {
        client.destroy();
        sseClients.delete(client);
      }
    }
  }

  // Sondeo: caza cambios hechos por el cron o la CLI (no por rutas POST).
  const livePoll = setInterval(() => broadcastLive(), 5_000);
  livePoll.unref();
  // Latido: mantiene abiertas las conexiones tras proxys perezosos.
  const liveBeat = setInterval(() => {
    for (const client of sseClients) {
      if (client.writableEnded || client.destroyed) continue;
      if (!client.write(": ping\n\n")) {
        client.destroy();
        sseClients.delete(client);
      }
    }
  }, 25_000);
  liveBeat.unref();

  return createHttpServer(async (req, res) => {
    const url = new URL(req.url ?? "/", "http://gatanas.local");
    // Un HEAD merece la misma respuesta que un GET (sin cuerpo; node lo recorta).
    const method = req.method === "HEAD" ? "GET" : req.method;
    // El impuesto de gato: cobrado en cada respuesta, sin excepción.
    res.setHeader("X-Cat-Tax", catTax());
    try {
      if (method === "GET" && (url.pathname === "/" || url.pathname === "/lair" || url.pathname === "/guarida")) {
        const m = deps.memory.state;
        const snapshot: LairSnapshot = {
          name: deps.cfg.name,
          memory: m,
          alive: deps.scheduler.isAlive,
          awake: deps.scheduler.isAlive && !deps.scheduler.inRestoration,
          lastWatchAt: m.lastWatchAt,
          voiceOk: true,
          lives: m.livesRemaining,
          purrDrought: deps.memory.purrDrought(deps.nowIso()),
          routine: { patrolSec: deps.cfg.huntIntervalSec },
          census: await censusNow(),
          journal: await journal.recent(3),
          now: deps.nowIso(),
        };
        res.writeHead(200, {
          "Content-Type": "text/html; charset=utf-8",
          "Cache-Control": "no-store",
          ...SECURITY_HEADERS,
        });
        res.end(lairHtml(snapshot));
        return;
      }

      if (method === "GET" && url.pathname === "/robots.txt") {
        // La política de puertas de la guarida, redactada por su dueño.
        res.writeHead(200, { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" });
        res.end(
          [
            "# the lair's door policy. by Gatanás. do not edit: he will notice.",
            "User-agent: *",
            "Disallow: /api/",
            "",
            "# the tofu is aging. leave it be.",
            "Disallow: /tofu",
            "",
            "# everything else: sniff politely.",
            "",
          ].join("\n"),
        );
        return;
      }

      if (method === "GET" && url.pathname === "/api/census") {
        json(res, 200, await censusNow());
        return;
      }

      if (method === "GET" && url.pathname === "/api/journal") {
        json(res, 200, { entries: await journal.recent(10) });
        return;
      }

      if (method === "GET" && url.pathname === "/api/status") {
        const m = deps.memory.state;
        json(res, 200, {
          name: deps.cfg.name,
          alive: deps.scheduler.isAlive,
          awake: !deps.scheduler.inRestoration,
          lives: m.livesRemaining,
          purrs: m.purrs,
          churus: m.churus,
          hunts: m.hunts,
          gifts: m.gifts.length,
          lastHuntAt: m.lastHuntAt,
          lastWatchAt: m.lastWatchAt,
          wallet: deps.wallet.state(),
          opinion: m.opinion?.quote ?? null,
        });
        return;
      }

      if (method === "GET" && url.pathname === "/api/gifts") {
        json(res, 200, { gifts: deps.memory.state.gifts.slice(0, 50) });
        return;
      }

      if (method === "GET" && url.pathname === "/api/lives") {
        json(res, 200, deps.lives.state);
        return;
      }

      if (method === "GET" && url.pathname === "/api/live") {
        // La sala tiene aforo: un observador de pie no tumba la guarida.
        if (sseClients.size >= 200) {
          json(res, 503, { reply: "The lair is full of watchers. Try again later. miau." }, { "Retry-After": "30" });
          return;
        }
        res.writeHead(200, {
          "Content-Type": "text/event-stream; charset=utf-8",
          "Cache-Control": "no-store",
          "X-Accel-Buffering": "no",
          ...SECURITY_HEADERS,
        });
        res.write("retry: 4000\n\n");
        const first = liveState();
        if (!prev) prev = first;
        res.write(`data: ${JSON.stringify(first)}\n\n`);
        sseClients.add(res);
        req.on("close", () => {
          sseClients.delete(res);
        });
        return;
      }

      if (method === "POST" && url.pathname === "/api/chat") {
        if (!chatLimit()) {
          json(res, 429, { reply: "Stop writing me. I'm a cat, not a chatbot. miau." }, { "Retry-After": "45" });
          return;
        }
        const body = await readBody(req);
        let message = "";
        try {
          const parsed = (JSON.parse(body) as { message?: unknown }).message;
          if (typeof parsed !== "string") throw new Error("message must be a string");
          message = parsed;
        } catch {
          json(res, 400, { reply: "That wasn't a valid meow." });
          return;
        }
        if (deps.scheduler.inRestoration) {
          json(res, 200, { reply: "I'm reviving. Don't talk to me right now. prrrr." });
          return;
        }
        const reply = await speak(deps.voice, deps.memory.state, message.slice(0, 1200));
        json(res, 200, { reply });
        return;
      }

      if (method === "POST" && url.pathname === "/api/purr") {
        if (!purrLimit()) {
          json(res, 429, {
            reply: "Prrrr. Enough for today. And you still complain I don't work.",
            purrs: deps.memory.state.purrs,
          }, { "Retry-After": "45" });
          return;
        }
        const n = deps.memory.purr();
        await deps.memory.save();
        json(res, 200, {
          purrs: n,
          reply:
            n === 1
              ? "Prrrr. That's the first one. Don't get used to it."
              : `Prrrr. ${n} pets. Still waiting for the churus.`,
        });
        broadcastLive("someone petted the cat. it allowed it.");
        return;
      }

      if (method === "POST" && url.pathname === "/api/churus") {
        if (!churusLimit()) {
          json(res, 429, {
            reply: "Enough churus for now. A cat gets dizzy. prrrr.",
            churus: deps.memory.state.churus,
          }, { "Retry-After": "45" });
          return;
        }
        const n = deps.memory.giveChurus();
        await deps.memory.save();
        json(res, 200, { churus: n, reply: churusReply(n) });
        broadcastLive("someone just fed the cat a churu.");
        return;
      }

      if (method === "POST" && url.pathname === "/api/hunt") {
        if (!huntLimit()) {
          json(res, 429, { reply: "The cat is tired of hunting. Try again in a minute." }, { "Retry-After": "60" });
          return;
        }
        if (!(await deps.huntAvailable())) {
          json(res, 503, { reply: "I don't have the key to hunt inside my own house right now. miau." });
          return;
        }
        const out = await deps.scheduler.huntNow("request");
        json(res, 200, {
          reply:
            out === null
              ? "I'm reviving. Not hunting right now."
              : out.ran
                ? `I brought ${out.gifts.length === 1 ? "1 gift" : `${out.gifts.length} gifts`} from ${out.found === 1 ? "1 finding" : `${out.found} findings`}.`
                : (out.reason ?? "The hunt didn't happen."),
          outcome: out,
        });
        if (out && out.ran) broadcastLive("the cat returns from a hunt. check the lair.");
        return;
      }

      if (method === "POST" && url.pathname === "/api/revive") {
        if (!lifeLimit()) {
          json(res, 429, { reply: "A cat doesn't die that many times per minute." }, { "Retry-After": "45" });
          return;
        }
        const body = await readBody(req);
        let reason = "because I felt like it";
        try {
          const parsed = (JSON.parse(body || "{}") as { reason?: unknown }).reason;
          if (typeof parsed === "string" && parsed.trim()) reason = parsed;
        } catch {
          /* el motivo es opcional */
        }
        const reply = await deps.scheduler.performRevival(reason.slice(0, 200));
        json(res, 200, { reply, lives: deps.lives.state });
        broadcastLive("the cat just used one of its nine lives.");
        return;
      }

      if (method === "GET" && !url.pathname.startsWith("/api/")) {
        // 404 con opinión: para navegantes. Para /api, el JSON de siempre.
        res.writeHead(404, {
          "Content-Type": "text/html; charset=utf-8",
          "Cache-Control": "no-store",
          ...SECURITY_HEADERS,
        });
        res.end(notFoundHtml());
        return;
      }
      json(res, 404, { reply: "Nothing here. Not even a box. miau." });
    } catch (err) {
      if ((err as Error & { statusCode?: number }).statusCode === 413) {
        json(res, 413, { reply: "That meow is too big. Keep it under 64 KiB. miau." });
        return;
      }
      console.error("error in the lair:", err);
      json(res, 500, { reply: "I choked on something. Try again. prrrr." });
    }
  });
}
