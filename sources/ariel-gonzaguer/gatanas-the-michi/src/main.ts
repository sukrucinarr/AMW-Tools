/**
 * Gatanás, arrancado a mano.
 *
 * Este es el punto de entrada real del proceso. Orden de arranque:
 *  1. lee su acta del disco,
 *  2. pregunta al gateway si lo reconoce (si no, caza sin voz),
 *  3. enciende el pulso (cacería, vigilia, rumia),
 *  4. sirve la guarida en el puerto 8080.
 */
import path from "node:path";
import { createServer } from "./lair-server.js";
import { realCensus } from "./census.js";
import { loadConfig } from "./config.js";
import { SpritesApi, Voice } from "./habitat.js";
import { HuntEngine } from "./hunt.js";
import { Journal } from "./journal.js";
import { NineLives } from "./lives.js";
import { Memory } from "./memory.js";
import { Scheduler } from "./scheduler.js";
import { Judge } from "./typesafe.js";
import { Wallet } from "./wallet.js";

export function log(msg: string): void {
  console.log(`[${new Date().toISOString()}] ${msg}`);
}

async function main(): Promise<void> {
  const cfg = loadConfig();
  const token = process.env.SPRITES_TOKEN?.trim() || null;

  const memory = new Memory(path.join(cfg.home, "memory.json"), cfg.name, cfg.lairCapacity, cfg.lives);
  await memory.load();
  log(`acta at ${memory.path} · ${memory.state.gifts.length} gifts · ${memory.state.livesRemaining} lives`);

  const voice = new Voice(cfg.gatewayBase, cfg.openrouterConnection, cfg.models, cfg.modelTimeoutMs, cfg.chatModelFallbacks);
  const judge = new Judge(cfg.gatewayBase, cfg.typesafeConnection, cfg.judgeModel, cfg.modelTimeoutMs, log);
  log(`the System One judge is wired: ${cfg.judgeModel} via the gateway (it only speaks when the reflex doubts).`);
  const api = new SpritesApi(cfg.spriteBaseUrl, token, cfg.spriteName);
  const wallet = new Wallet(cfg, memory);
  const lives = new NineLives(cfg, memory, api);

  const reachable = await voice.reachable();
  log(
    reachable
      ? "the gateway recognizes me: I have a voice."
      : "the gateway doesn't recognize me: I hunt in silence until it pays attention.",
  );

  const hunt = new HuntEngine(cfg, {
    voice: reachable ? voice : null,
    judge,
    memory,
    wallet,
    nowIso: () => new Date().toISOString(),
    log,
  });

  // El diario de guardia: un archivo real junto al acta.
  const journal = new Journal(path.join(cfg.home, "journal.txt"), () => new Date().toISOString());

  const scheduler = new Scheduler({
    cfg,
    memory,
    voice: reachable ? voice : null,
    wallet,
    hunt,
    journal,
    now: () => Date.now(),
    nowIso: () => new Date().toISOString(),
  });

  const server = createServer({
    cfg,
    memory,
    voice,
    wallet,
    scheduler,
    lives,
    huntAvailable: async () => true,
    journal,
    census: realCensus,
    nowIso: () => new Date().toISOString(),
  });

  await new Promise<void>((resolve) => server.listen(cfg.port, "0.0.0.0", resolve));
  log(`the lair is served on 0.0.0.0:${cfg.port}`);
  await scheduler.start();

  const shutdown = async (why: string) => {
    log(`shutting down: ${why}. Gatanás saves the acta and goes to bed.`);
    scheduler.stop();
    await memory.save();
    server.close(() => process.exit(0));
    setTimeout(() => process.exit(0), 2000).unref();
  };
  process.on("SIGTERM", () => void shutdown("SIGTERM"));
  process.on("SIGINT", () => void shutdown("SIGINT"));
}

main().catch((err) => {
  console.error("Gatanás couldn't be born:", err);
  process.exit(1);
});
