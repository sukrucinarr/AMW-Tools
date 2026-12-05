/**
 * La guarida de regalos: la página que sirve el Sprite en su URL.
 *
 * Estética: gato callejero, servidor viejo, noche. Sin frameworks, sin CDNs,
 * sin build: una sola página HTML con su CSS y su JS. El gato lo revisa desde
 * el chat, no con formularios. Todo lo visible está en inglés para los jueces;
 * el navegador lo traduce nativamente a cualquier otro idioma.
 */
import type { Gift } from "./prey.js";
import { giftGlyph, giftLabel } from "./prey.js";
import { opinionBody } from "./opinion.js";
import { puraVidaTag } from "./narrate.js";
import type { Census } from "./census.js";
import type { JournalEntry } from "./journal.js";
import type { GatanasMemory } from "./memory.js";

export interface LairSnapshot {
  name: string;
  memory: GatanasMemory;
  alive: boolean;
  awake: boolean;
  lastWatchAt: string | null;
  voiceOk: boolean;
  lives: number;
  purrDrought: number;
  /** Su rutina real: los intervalos que el scheduler de verdad respeta. */
  routine: { patrolSec: number };
  /** El padrón de procesos real del Sprite (null si ps no contestó). */
  census: Census | null;
  /** Las últimas líneas del diario de guardia, la más nueva primero. */
  journal: JournalEntry[];
  now: string;
}

/** Segundos → "every 15 min" / "every 30 s" / "every 2 h". */
function humanEvery(sec: number): string {
  if (sec >= 3600 && sec % 3600 === 0) return `every ${sec / 3600} h`;
  if (sec >= 60) return `every ${Math.round(sec / 60)} min`;
  return `every ${sec} s`;
}

/** La línea del censo, contada como quien lleva un padrón de edificio. */
function censusLine(c: Census | null): string {
  if (!c) return "census — the census taker was bitten. counts are pending.";
  if (c.note) return `census — ${esc(c.note)}`;
  const zombies = c.zombies
    ? `, ${c.zombies} zombie${c.zombies === 1 ? "" : "s"} (gerald, resting)`
    : " · no zombies today, which he finds suspicious";
  const elder = c.elder ? ` · the elder: ${esc(c.elder.comm)}, up ${esc(c.elder.up)}` : "";
  return `census — ${c.total} processes in the house${zombies}${elder}`;
}

/** La línea de vidas gastadas, con sus nombres de expediente. */
function livesLine(m: GatanasMemory): string {
  // Cada vida gastada dejó un evento real (sacrificada o restaurada);
  // el renacimiento no gasta: repone.
  const spent = m.lifeEvents.filter((e) => e.kind === "sacrificed" || e.kind === "restored");
  if (spent.length === 0) return "lives spent — none. all nine accounted for.";
  const names = spent
    .slice(-3)
    .map((e) => `“${esc(e.name ?? e.kind)}”`)
    .join(", ");
  const more = spent.length > 3 ? ` and ${spent.length - 3} more` : "";
  return `lives spent — ${spent.length}: ${names}${more}.`;
}

/** La línea del diario, si ya hay guardia asentada. */
function journalLine(j: JournalEntry[]): string {
  const first = j[0];
  return first
    ? `journal — last watch: “${esc(first.line)}”`
    : "journal — the first entry lands after tonight's patrol.";
}

// --- las burbujas de pensamiento -------------------------------------------
// Datos curiosos que Gatanás suelta por la guarida donde antes flotaban los
// trastos dibujados. Cuatro temas (tofu fermentado, Costa Rica, su humano y
// Fly.io), intercalados para que toda ráfaga muestre temas distintos.
const FACTS: Array<[topic: string, text: string]> = [
  ["fermented tofu fact", "it is called the cheese of the East: aged in brine and rice wine until it turns creamy. patience you can spread."],
  ["a Costa Rica fact", "no army since 1948. the budget went to schools and hospitals instead. a country that chose naps over fights. correct."],
  ["about my human", "he says “just five more minutes” at the keyboard and means forty. I timed it. twice."],
  ["a Fly.io fact", "apps run on real hardware in dozens of cities, close to whoever uses them. my lair is one Sprite among many. I am local."],
  ["fermented tofu fact", "one cube can carry around ten times the salt of fresh tofu. flavor with a criminal record. I still bow to it."],
  ["a Costa Rica fact", "0.03% of the planet’s land hosts around 6% of all known species. density matters. ask my acta."],
  ["about my human", "he leaves files rotting in /tmp like an un-scooped box, and still counts every pet with precision. a complicated creature. I keep him."],
  ["a Fly.io fact", "machines there wake in about a second. even I take longer to admit I am awake."],
  ["fermented tofu fact", "the fried street version is famous for announcing itself from another block. like a good hunt: you hear it first."],
  ["a Costa Rica fact", "“pura vida” works as hello, goodbye and philosophy, all in two words. pura vida, like my Costa Rican with mustache human says."],
  ["about my human", "refactored something at 3 a.m. and called it a small change. the diff disagreed. I filed the diff."],
  ["a Fly.io fact", "microVMs boot in milliseconds on their metal. the leaf remains emotionally faster."],
];

export function lairHtml(s: LairSnapshot): string {
  // El gato se dibuja según lo que está pasando. Los estados los decide el
  // servidor; el cliente solo los pinta.
  const cat = s.alive ? (s.awake ? CAT_AWAKE : CAT_SLEEP) : CAT_TRANCE;
  const living = s.memory.gifts.filter((g) => !g.rejected);
  const gpus = living.filter((g) => g.kind === "gpu").length;
  const tofu = living.filter((g) => g.kind === "tofu").length;
  const leaves = living.filter((g) => g.kind === "leaf").length;

  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>${esc(s.name)} · the lair of gifts</title>
<meta name="description" content="A street cat lives inside a Fly.io Sprite and brings you gifts of dubious value.">
<meta property="og:title" content="${esc(s.name)} · the lair of gifts">
<meta property="og:description" content="${esc(puraVidaTag(s.memory.opinion ? opinionBody(s.memory.opinion.quote) : "The cat still watches you without an opinion."))}">
<meta property="og:type" content="website">
<link rel="icon" href="data:image/svg+xml,${encodeURIComponent(CAT_FAVICON)}">
<style>${CSS}</style>
</head>
<body>
<a class="skip" href="#msg">Skip to the chat</a>
<div class="paws" id="paws" aria-hidden="true"></div>
<div class="clutter" id="facts" aria-hidden="true"></div>
<main>
  <aside class="note">back in 15. do not touch the tofu. it is aging, and it knows. — G.</aside>
  <header class="masthead">
    <button class="catface" type="button" data-mood="${s.alive ? (s.awake ? "awake" : "sleep") : "trance"}" aria-label="Pet the cat">${cat}<span class="bubble" id="bubble" aria-hidden="true"></span></button>
    <h1>${esc(s.name)}</h1>
    <p class="tagline">Hi, I'm ${esc(s.name)}. I live inside this Sprite. I hunt at night and bring you gifts of dubious value. You're looking at my lair.</p>
    <p class="status ${s.alive ? "ok" : "bad"}">
      ${s.alive
        ? s.awake
          ? "the cat is here, watching"
          : "the cat sleeps. the Sprite sleeps. all in order"
        : "the cat is in a trance: it's being restored from one of its lives"}
      <span class="dot"></span>
    </p>
    <p class="ticker" id="ticker" aria-hidden="true">the Sprite hums. the cat pretends not to hear.</p>
  </header>

  <section class="opinion" aria-label="The cat's opinion of you">
    <h2>My opinion of my human</h2>
    <p id="opinion-text" data-ts="${esc(s.memory.opinion?.ts ?? "")}">${s.memory.opinion ? esc(puraVidaTag(opinionBody(s.memory.opinion.quote))) : "This human hasn't given me reasons to opine yet. Which is, in fact, an opinion."}</p>
  </section>

  <section class="desk" aria-label="The cat's paperwork">
    <h2>The paperwork</h2>
    <ul>
      <li><b>routine</b> — patrol ${humanEvery(s.routine.patrolSec)} · wake-up probe every 30 s · one opinion of you per day, budget permitting</li>
      <li>${censusLine(s.census)}</li>
      <li>${livesLine(s.memory)}</li>
      <li>${journalLine(s.journal)}</li>
    </ul>
  </section>

  <section class="guarida" aria-label="The lair of gifts">
    <h2>The lair</h2>
    <div id="lair-list" data-top="${esc(living[0]?.id ?? "")}">
    ${living.length === 0 ? emptyLair(s) : living.slice(0, 30).map((g, i) => giftCard(g, i)).join("\n")}
    </div>
  </section>

  <section class="stats" aria-label="The cat's figures">
    <div class="stats-head">
      <h2>The figures</h2>
      <span class="live" id="live"><span class="dot"></span><span class="live-label">connecting…</span></span>
    </div>
    <div class="grid">
      <div class="stat" data-stat="lives"><span class="n">${s.lives}</span><span class="l">lives</span></div>
      <div class="stat" data-stat="purrs"><span class="n">${s.memory.purrs}</span><span class="l">pets</span></div>
      <div class="stat" data-stat="churus"><span class="n">${s.memory.churus}</span><span class="l">churus</span></div>
      <div class="stat" data-stat="hunts"><span class="n">${s.memory.hunts}</span><span class="l">hunt rounds</span></div>
      <div class="stat" data-stat="gpu"><span class="n">${gpus}</span><span class="l">GPUs found</span></div>
      <div class="stat" data-stat="tofu"><span class="n">${tofu}</span><span class="l">fermented tofus</span></div>
      <div class="stat" data-stat="leaf"><span class="n">${leaves}</span><span class="l">tree leaves</span></div>
    </div>
  </section>

  <section class="chat" aria-label="Talk to the cat">
    <h2>Talk to the cat</h2>
    <div id="hilo" class="fila" role="log" aria-live="polite" aria-relevant="additions"></div>
    <form id="form" autocomplete="off">
      <label class="sr" for="msg">Your message</label>
      <textarea id="msg" rows="2" maxlength="1200" placeholder="Say something to it. It doesn't bite, but it doesn't forgive either." required></textarea>
      <div class="botonera">
        <button type="submit">Meow</button>
        <button type="button" id="churus" class="sec">Give churu</button>
        <button type="button" id="purr" class="sec">Pet</button>
      </div>
    </form>
  </section>

  <details class="how">
    <summary>How does this site work?</summary>
    <div class="how-body">
      <p>This page is a single HTML file with its CSS and JS inside, served by
      the standard library's <code>node:http</code>. No frameworks, no CDNs, no
      build, no cookies and no trackers: everything you see is generated by the
      same Node process that is the cat.</p>
      <p>The data comes from the cat's <strong>acta</strong> (<code>memory.json</code>),
      a small JSON file on the Sprite's persistent disk: gifts, pets, churus,
      lives and its opinion of you. The disk survives the Sprite's naps, so the
      cat wakes up remembering everything.</p>
      <p>What happens behind the scenes:</p>
      <ul>
        <li>Every <code>GATANAS_HUNT_INTERVAL_SEC</code> (15 min by default) the cat
        patrols its house: zombie processes, disk, services and logs. The diet
        decides the gift (GPU, tofu or leaf) with fixed rules; the LLM only
        narrates it.</li>
        <li>The chat travels through the <strong>Sprites connector gateway</strong> to
        OpenRouter (<code>:free</code> models with a paid fallback). The key never
        reaches the cat; the wallet watches the spend and makes it fast if it
        gets close to the cap.</li>
        <li>While the model thinks, you see <em>“Gatanás is thinking about what to
        meow back…”</em>. There is no streaming: the answer arrives whole, with
        the manners of a cat.</li>
        <li>The figures update <strong>live</strong> over a one-way SSE channel
        (<code>GET /api/live</code>): if someone feeds the cat while you watch,
        you see the counter jump. No polling, no websockets, no libraries.</li>
        <li>The page is odd on purpose: the cat blinks, watches your
        cursor and mutters his opinions at the screen. Type
        <code>meow</code> anywhere and see what happens.</li>
      </ul>
      <p>The JSON API, in case you want to talk to it without the page:</p>
      <ul>
        <li><code>GET /api/status</code> · <code>GET /api/gifts</code> · <code>GET /api/lives</code> · <code>GET /api/live</code> (SSE)</li>
        <li><code>POST /api/chat</code> <code>{"message":"..."}</code> ·
        <code>POST /api/purr</code> · <code>POST /api/churus</code> ·
        <code>POST /api/hunt</code></li>
      </ul>
      <p>The write routes have per-minute rate limits: a cat tolerates very
      little traffic. Everything dynamic is HTML-escaped, including what the
      model writes.</p>
    </div>
  </details>

  <details class="how">
    <summary>The API — go ahead, sniff around</summary>
    <div class="how-body">
      <p>Everything the lair shows, it says through this API. The page holds
      no data of its own: it paints what the acta says. The reading routes
      are open JSON — click one, it opens in a new tab.</p>
      <table class="api">
        <tr><td><a href="/api/status" target="_blank" rel="noopener"><code>GET /api/status</code></a></td><td>the whole state: lives, hunts, purrs, churus, the opinion of you</td></tr>
        <tr><td><a href="/api/gifts" target="_blank" rel="noopener"><code>GET /api/gifts</code></a></td><td>the last 50 gifts, with narration and dissection</td></tr>
        <tr><td><a href="/api/lives" target="_blank" rel="noopener"><code>GET /api/lives</code></a></td><td>lives left, spent lives with names, checkpoints</td></tr>
        <tr><td><a href="/api/census" target="_blank" rel="noopener"><code>GET /api/census</code></a></td><td>the real process census (yes, gerald is in there)</td></tr>
        <tr><td><a href="/api/journal" target="_blank" rel="noopener"><code>GET /api/journal</code></a></td><td>the night journal: one line per hunt, from disk</td></tr>
        <tr><td><a href="/robots.txt" target="_blank" rel="noopener"><code>GET /robots.txt</code></a></td><td>the door policy, in cattitude</td></tr>
        <tr><td><code>GET /api/live</code></td><td>SSE: the counters jump live while you watch (your browser is already using it)</td></tr>
      </table>
      <p>The action routes are POST and rate-limited (429 with
      <code>Retry-After</code>): <code>/api/chat</code> <code>{"message": "…"}</code> ·
      <code>/api/purr</code> · <code>/api/churus</code> ·
      <code>/api/hunt</code> (one hunt round now). Abusive bodies get a 413
      under 64 KiB. Every response carries an <code>X-Cat-Tax</code> — he
      collects fast.</p>
    </div>
  </details>

  <footer>
    <p>Runs on <a href="https://fly.io/sprites">Fly.io Sprites</a> · talks through the Sprites connector gateway (OpenRouter) · keeps its acta on its own disk.</p>
    <p class="pico">${esc(s.name)} · lives: ${s.lives} · last hunt: ${s.memory.lastHuntAt ? esc(timeAgo(s.memory.lastHuntAt, s.now)) : "never"} · awake since ${s.lastWatchAt ? esc(timeAgo(s.lastWatchAt, s.now)) : "it was born"}</p>
  </footer>
</main>
<p class="sr" id="announcer" role="status" aria-atomic="true"></p>
<script>${JS}</script>
</body>
</html>`;
}

function giftCard(g: Gift, i: number): string {
  const stamp = g.kind === "gpu" ? "PRIZE" : g.kind === "tofu" ? "AGED" : "FREE";
  return `<article class="gift ${g.kind}" data-id="${esc(g.id)}" data-stamp="${stamp}" style="--d:${(i % 12) * 60}ms">
  <span class="emoji">${giftGlyph(g.kind)}</span>
  <div class="body">
    <h3>${esc(giftLabel(g.kind))}</h3>
    <p class="narration">${esc(puraVidaTag(g.narration))}</p>
    <p class="meta">hunted ${esc(g.preyTitle)} · ${esc(timeAgo(g.at, new Date().toISOString()))}</p>
    ${g.kind !== "leaf" ? `<p class="advice">Dissection: ${esc(g.advice)}</p>` : ""}
  </div>
</article>`;
}

function emptyLair(s: LairSnapshot): string {
  return `<p class="empty">The lair is empty. The cat is in its first night of hunting. Come back in a while, or call it on the chat to see if it finds something.</p>
<p class="empty small">Meanwhile: this Sprite has ${s.memory.watches} watches. Every watch is a meow. Nobody hears them, but there they stay.</p>`;
}

function esc(s: string): string {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function timeAgo(iso: string, nowIso: string): string {
  const diff = (Date.parse(nowIso) - Date.parse(iso)) / 1000;
  if (!Number.isFinite(diff)) return "in a strange amount of time";
  if (diff < 60) return "seconds ago";
  const mins = Math.round(diff / 60);
  if (diff < 3600) return `${mins} min ago`;
  const hours = Math.round(diff / 3600);
  if (diff < 86400) return `${hours} h ago`;
  const days = Math.round(diff / 86400);
  return `${days} ${days === 1 ? "day" : "days"} ago`;
}

const CAT_AWAKE = `<pre class="art" aria-hidden="true"> /\\_/\\
( <span class="eye">o.o</span> )   Gatanás, awake
 &gt; ^ &lt;</pre>`;

const CAT_SLEEP = `<pre class="art" aria-hidden="true"> /\\_/\\
( -.- )   zZz
 &gt; ^ &lt;</pre>`;

const CAT_TRANCE = `<pre class="art" aria-hidden="true"> /\\_/\\
( x.x )   reviving
 &gt; ^ &lt;</pre>`;

const CAT_FAVICON = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><text y=".9em" font-size="90">🐈‍⬛</text></svg>`;

const CSS = `
:root{--bg:#f4ead3;--ink:#332617;--dim:#6f5d44;--line:#dcc9a4;--gpu:#a34a15;--tofu:#4e6e41;--leaf:#7a5b33;--hot:#a83a2e}
*{box-sizing:border-box}
html{background:var(--bg);color:var(--ink);font:16px/1.6 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
body{margin:0;min-height:100vh;background:radial-gradient(1100px 550px at 75% -10%,rgba(163,74,21,.07) 0,transparent 60%),radial-gradient(900px 500px at -10% 110%,rgba(78,110,65,.07) 0,transparent 55%),var(--bg)}
::selection{background:var(--gpu);color:var(--bg)}
a{color:var(--tofu)}
main{max-width:860px;margin:0 auto;padding:56px 22px 72px}
h1{font-size:2.3rem;letter-spacing:-.02em;margin:.2em 0;animation:tilt 11s ease-in-out infinite;text-shadow:0 1px 0 rgba(51,38,23,.14)}
@keyframes tilt{0%,88%{transform:none}90%{transform:rotate(1.6deg)}92%{transform:rotate(-1.2deg)}94%,100%{transform:none}}
h2{font-size:.78rem;text-transform:uppercase;letter-spacing:.26em;color:var(--dim);font-weight:600;margin:0 0 16px}
/* marca decorativa sin texto: los pseudo-contenidos verbales ensucian el SR */
h2::before{content:"";display:inline-block;width:14px;height:2px;background:var(--gpu);vertical-align:middle;margin-right:9px}
.catface{color:var(--dim);display:inline-block;cursor:pointer;border:0;background:none;font:inherit;text-align:left;border-radius:8px;padding:6px 10px;margin-left:-10px;transition:background .2s,transform .15s;transform-origin:50% 80%}
.catface:hover{background:rgba(163,74,21,.08)}
.catface:active{transform:scale(.96)}
.art{margin:0;font-size:.9rem;line-height:1.18;color:var(--dim)}
.eye{color:var(--gpu);text-shadow:0 0 6px rgba(163,74,21,.3)}
.tagline{color:var(--dim);max-width:62ch}
.status{font-size:.85rem;display:flex;align-items:center;gap:10px;color:var(--dim)}
.status.ok .dot{background:var(--tofu)}
.status.bad .dot{background:var(--hot)}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--dim);animation:pulse 2.4s infinite}
@keyframes pulse{50%{opacity:.3}}
.ticker{overflow:hidden;white-space:nowrap;border:1px solid var(--line);border-left:3px solid var(--gpu);border-radius:6px;padding:9px 0;margin-top:20px;color:var(--dim);font-size:.8rem;background:rgba(255,250,240,.7);min-height:2.4em}
.ticker span{display:inline-block;padding-left:100%;animation:marquee 30s linear infinite}
.ticker.hot span{color:var(--ink);animation-duration:16s}
@keyframes marquee{from{transform:translateX(0)}to{transform:translateX(-100%)}}
.opinion{border-left:3px solid var(--gpu);padding:6px 0 6px 20px;margin:46px 0;position:relative}
.opinion::before{content:"";position:absolute;left:-8px;top:0;width:9px;height:9px;background:var(--gpu);transform:rotate(45deg)}
.opinion p{font-size:1.08rem;font-style:italic;margin:0}
.guarida{margin:52px 0}
.gift{position:relative;display:grid;grid-template-columns:3rem 1fr;gap:14px;border:1px solid var(--line);border-radius:8px;padding:18px;margin-bottom:14px;background:linear-gradient(180deg,#fbf3df,#f6ecd4);animation:arrive .45s backwards;animation-delay:var(--d,0ms);transition:transform .18s,box-shadow .18s}
@keyframes arrive{from{opacity:0;transform:translateY(10px)}}
.gift:hover{transform:translateY(-2px)}
.gift.gpu:hover{box-shadow:0 8px 26px -10px rgba(163,74,21,.35)}
.gift.tofu:hover{box-shadow:0 8px 26px -10px rgba(78,110,65,.35)}
.gift.leaf:hover{box-shadow:0 8px 26px -10px rgba(122,91,51,.35)}
.gift::after{content:attr(data-stamp);position:absolute;top:12px;right:14px;font-size:.58rem;letter-spacing:.24em;border:1px solid currentColor;border-radius:4px;padding:2px 8px;transform:rotate(5deg)}
.gift.gpu{border-left:3px solid var(--gpu)}
.gift.tofu{border-left:3px solid var(--tofu)}
.gift.leaf{border-left:3px solid var(--leaf)}
.gift.gpu::after{color:var(--gpu)}
.gift.tofu::after{color:var(--tofu)}
.gift.leaf::after{color:var(--leaf)}
.gift .emoji{line-height:1;align-self:start}
.glyph{width:40px;height:40px;display:block}
.gift h3{margin:0 0 4px;font-size:1rem}
.narration{margin:0 0 8px}
.meta,.advice{font-size:.78rem;color:var(--dim);margin:2px 0}
.advice{border-top:1px dashed var(--line);padding-top:6px;margin-top:8px}
.empty{color:var(--dim);border:1px dashed var(--line);padding:20px;border-radius:8px}
.empty.small{font-size:.85rem}
.stats{margin:50px 0}
.stats-head{display:flex;align-items:baseline;justify-content:space-between;gap:12px;flex-wrap:wrap}
.stats-head h2{margin:0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(112px,1fr));gap:10px;margin-top:16px}
.stat{border:1px solid var(--line);border-radius:8px;padding:14px;background:linear-gradient(180deg,#fbf3df,#f6ecd4)}
.stat .n{display:block;font-size:1.6rem;color:var(--gpu);font-variant-numeric:tabular-nums}
.stat[data-stat="tofu"] .n{color:var(--tofu)}
.stat .l{display:block;font-size:.66rem;color:var(--dim);text-transform:uppercase;letter-spacing:.14em;margin-top:3px}
.stat .n.pop{animation:pop .55s}
@keyframes pop{30%{transform:scale(1.3);color:var(--hot)}}
.live{display:inline-flex;align-items:center;gap:8px;font-size:.68rem;letter-spacing:.18em;text-transform:uppercase;color:var(--dim);border:1px solid var(--line);border-radius:999px;padding:4px 12px}
.live .dot{width:7px;height:7px}
.live.on{color:var(--tofu);border-color:rgba(78,110,65,.45)}
.live.on .dot{background:var(--tofu)}
.live.off{color:var(--hot)}
.live.off .dot{background:var(--hot)}
.chat{margin:52px 0;border-top:1px solid var(--line);padding-top:36px}
.fila{display:flex;flex-direction:column;gap:10px;margin-bottom:14px}
.turn{border:1px solid var(--line);border-radius:8px;padding:10px 14px;max-width:92%;animation:arrive .3s backwards}
.turn.user{align-self:flex-end;background:#eee1c4;color:var(--dim)}
.turn.cat{align-self:flex-start;background:#edf0de}
.turn.cat:not(.pensando){border-left:3px solid var(--tofu)}
.pensando{color:var(--dim);font-style:italic;animation:pulse 1.4s infinite}
form{display:flex;flex-direction:column;gap:10px}
textarea{width:100%;background:#fdf7ea;border:1px solid var(--line);color:var(--ink);font:inherit;padding:12px;border-radius:8px;resize:vertical}
textarea::placeholder{color:var(--dim);opacity:1}
textarea:focus,.catface:focus-visible,button:focus-visible,.how summary:focus-visible{outline:2px solid var(--gpu);outline-offset:2px}
.botonera{display:flex;gap:10px;flex-wrap:wrap}
button{font:inherit;background:var(--gpu);color:var(--bg);border:0;border-radius:8px;padding:10px 18px;cursor:pointer;font-weight:600}
button.sec{background:transparent;color:var(--ink);border:1px solid var(--line)}
button:hover{filter:brightness(1.12)}
button[disabled]{opacity:.5;cursor:wait}
.how{margin:44px 0;border-top:1px solid var(--line);padding-top:18px;font-size:.85rem;color:var(--dim)}
/* el escritorio de papel: rutina, censo, vidas y diario. burocracia felina. */
.desk{margin:44px 0;border:1px solid var(--line);border-radius:8px;padding:18px 20px;background:linear-gradient(180deg,#fbf3df,#f6ecd4)}
.desk h2{margin:0 0 10px;font-size:1.05rem}
.desk ul{margin:0;padding:0;list-style:none;font-size:.85rem;color:var(--dim)}
.desk li{padding:5px 0;border-top:1px dashed var(--line)}
.desk li:first-child{border-top:0}
.desk b{color:var(--ink);font-weight:600}
.how summary{cursor:pointer;color:var(--ink);font-size:.9rem;font-weight:600}
.how-body p{margin:12px 0}
.how-body ul{margin:10px 0;padding-left:20px}
.how-body li{margin:4px 0}
.api{width:100%;border-collapse:collapse;font-size:.8rem;margin:10px 0}
.api td{padding:5px 8px 5px 0;border-top:1px dashed var(--line);vertical-align:top}
.api tr:first-child td{border-top:0}
.api a{color:var(--gpu);font-weight:600}
.how code{background:#eadfc3;padding:1px 5px;border-radius:4px}
footer{margin-top:56px;border-top:1px solid var(--line);padding-top:18px;font-size:.78rem;color:var(--dim)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
/* WCAG 2.4.1: salto directo al chat, visible solo con teclado */
.skip{position:absolute;left:16px;top:-48px;z-index:70;background:var(--gpu);color:var(--bg);padding:10px 16px;border-radius:8px;font-weight:600;text-decoration:none;transition:top .15s}
.skip:focus{top:12px}
/* --- rarezas: susurros, huellas y ráfagas de glitch ---------------------- */
/* la burbuja: el gato dice cosas. con dueño, no como fantasma. */
.catface{position:relative}
.bubble{position:absolute;left:100%;top:-6px;margin-left:12px;width:max-content;max-width:230px;background:#fff9ec;border:1px solid var(--line);border-radius:12px;padding:9px 13px;font-size:.82rem;color:var(--ink);opacity:0;transform:translateY(5px) scale(.97);transition:opacity .45s,transform .45s;pointer-events:none;white-space:normal;z-index:30}
.bubble::before{content:"";position:absolute;left:-6px;top:18px;width:10px;height:10px;background:#fff9ec;border-left:1px solid var(--line);border-bottom:1px solid var(--line);transform:rotate(45deg)}
.bubble.show{opacity:1;transform:translateY(0) scale(1)}
/* la nota pegada con cinta: puro tío raro */
.note{float:right;clear:right;position:relative;transform:rotate(-2.4deg);background:#fffdf4;color:#43371f;font-family:"Comic Sans MS","Comic Sans","Segoe Print","Bradley Hand",cursive;font-size:.95rem;line-height:1.5;padding:16px 18px 14px;max-width:225px;margin:6px 4px 18px 22px;border-radius:2px;box-shadow:0 8px 18px rgba(51,38,23,.28)}
.note::before{content:"";position:absolute;top:-9px;left:50%;transform:translateX(-50%) rotate(-3deg);width:76px;height:20px;background:rgba(196,170,120,.4);box-shadow:0 1px 3px rgba(51,38,23,.15)}
/* el cursor es una huella. el gato camina contigo. */
body{cursor:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='26' height='26'><g fill='%236f5d44'><ellipse cx='13' cy='16.5' rx='5.2' ry='4.2'/><circle cx='6.5' cy='10' r='2.6'/><circle cx='11' cy='7' r='2.6'/><circle cx='15.5' cy='7' r='2.6'/><circle cx='20' cy='10' r='2.6'/></g></svg>") 13 13,auto}
a,button,summary{cursor:pointer}
.paws{position:fixed;inset:0;pointer-events:none;z-index:40;overflow:hidden}.paw{position:fixed;left:-5rem;width:36px;height:36px;opacity:0;animation:walk 4s linear forwards;background:radial-gradient(circle at 50% 66%,var(--dim) 0 8px,transparent 8px),radial-gradient(circle at 28% 34%,var(--dim) 0 4.5px,transparent 4.5px),radial-gradient(circle at 50% 24%,var(--dim) 0 4.5px,transparent 4.5px),radial-gradient(circle at 72% 34%,var(--dim) 0 4.5px,transparent 4.5px)}
@keyframes walk{0%{opacity:.75;transform:translateX(0) rotate(-12deg)}75%{opacity:.5}100%{opacity:0;transform:translateX(112vw) rotate(9deg)}}
/* la capa de burbujas de pensamiento: aparecen, se leen, se van */
.clutter{position:fixed;inset:0;pointer-events:none;z-index:40;overflow:hidden}
.fact{position:absolute;max-width:250px;background:#fff9ec;border:1px solid var(--line);border-radius:16px;padding:10px 13px;font-size:.78rem;line-height:1.45;color:var(--ink);opacity:0;transform:scale(.85) translateY(8px);transition:opacity .6s ease,transform .6s ease;box-shadow:0 2px 0 rgba(51,38,23,.06);white-space:normal}
.fact::before{content:"";position:absolute;left:18px;bottom:-9px;width:11px;height:11px;border-radius:50%;background:#fff9ec;border:1px solid var(--line)}
.fact::after{content:"";position:absolute;left:7px;bottom:-16px;width:6px;height:6px;border-radius:50%;background:#fff9ec;border:1px solid var(--line)}
.fact b{color:var(--gpu);font-weight:600}
.fact.show{opacity:.97;transform:scale(1) translateY(0)}
::-webkit-scrollbar{width:10px}
::-webkit-scrollbar-track{background:var(--bg)}
::-webkit-scrollbar-thumb{background:#d3bfa0;border-radius:5px}
::-webkit-scrollbar-thumb:hover{background:var(--gpu)}
@media (max-width:560px){h1{font-size:1.7rem}.gift{grid-template-columns:2.4rem 1fr;padding:14px}.bubble{display:none}.note{float:none;max-width:none;margin:10px 0 18px}}
@media (prefers-reduced-motion:reduce){
  *,*::before,*::after{animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important}
  .dot,.ticker span,.stat .n.pop,.pensando{animation:none!important}
  .paw,.fact{display:none}
  .ticker{overflow-x:auto}
}
`;

const JS = `
const $=function(s){return document.querySelector(s)};
const hilo=$('#hilo');
const form=$('#form');
const msg=$('#msg');
const purr=$('#purr');
const churus=$('#churus');
const catface=$('.catface');
const ticker=$('#ticker');
let pensando=null;
const calmMotion=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const scrollKind=calmMotion?'auto':'smooth';
function turn(who,text){
  const d=document.createElement('div');
  d.className='turn '+who;
  d.textContent=text;
  hilo.appendChild(d);
  d.scrollIntoView({block:'nearest',behavior:scrollKind});
}
function pensar(){
  if(pensando)return;
  pensando=document.createElement('div');
  pensando.className='turn cat pensando';
  pensando.textContent='Gatanás is thinking about what to meow back…';
  hilo.appendChild(pensando);
  pensando.scrollIntoView({block:'nearest',behavior:scrollKind});
}
function callar(){
  if(pensando){pensando.remove();pensando=null;}
}
async function post(url,body){
  const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});
  const j=await r.json().catch(()=>({reply:'prrrr (cable error)'}));
  return j;
}
// --- las cifras: cambian con un destello ---------------------------------
function bump(name,val){
  const box=document.querySelector('.stat[data-stat="'+name+'"] .n');
  if(!box||box.textContent===String(val))return;
  box.textContent=String(val);
  box.classList.remove('pop');
  void box.offsetWidth;
  box.classList.add('pop');
}
// --- el ticker de pensamientos -------------------------------------------
const thoughts=[
  'the fridge hums in B flat. suspicious.',
  'I counted the processes twice. one of them blinked.',
  'somewhere a log is growing. I know which one.',
  'the disk dreams of being 80% full. not on my watch.',
  'I saw your cursor move. hello.',
  'if nobody watches the Sprite, does it still purr?',
  "3 a.m. is my 9 a.m.",
  'I left a leaf in the lair. it means nothing. it means everything.',
  'the churus are never enough. this is not a complaint. or is it.',
  'pura vida, like my Costa Rican with mustache human says. or whatever this is.'
];
// La regla de la casa, en primer lugar: todo visitante ve el crédito apenas
// entra (y el video-demo lo captura siempre). Si un día el thought se borra,
// vuelve el arranque aleatorio.
let th=thoughts.findIndex(function(t){return t.startsWith('pura vida');});
if(th<0)th=Math.floor(Math.random()*thoughts.length);
function fillTicker(text,hot){
  if(!ticker)return;
  ticker.classList.toggle('hot',!!hot);
  ticker.innerHTML='';
  const s=document.createElement('span');
  s.textContent=text;
  ticker.appendChild(s);
}
fillTicker(thoughts[th%thoughts.length]);
setInterval(function(){th++;fillTicker(thoughts[th%thoughts.length]);},31000);
// --- el canal vivo (SSE) --------------------------------------------------
const rev={top:'',op:''};
(function(){
  const l=document.getElementById('lair-list');
  const o=document.getElementById('opinion-text');
  if(l)rev.top=l.getAttribute('data-top')||'';
  if(o)rev.op=o.getAttribute('data-ts')||'';
})();
function setLive(on,label){
  const el=document.getElementById('live');
  if(!el)return;
  el.classList.toggle('on',on);
  el.classList.toggle('off',!on);
  const l=el.querySelector('.live-label');
  if(l)l.textContent=label;
}
async function refreshBody(){
  try{
    const r=await fetch('/',{headers:{'Accept':'text/html'}});
    if(!r.ok)return;
    const doc=new DOMParser().parseFromString(await r.text(),'text/html');
    const nl=doc.getElementById('lair-list');
    const no=doc.getElementById('opinion-text');
    const l=document.getElementById('lair-list');
    const o=document.getElementById('opinion-text');
    if(l&&nl){l.innerHTML=nl.innerHTML;rev.top=nl.getAttribute('data-top')||'';}
    if(o&&no){o.innerHTML=no.innerHTML;rev.op=no.getAttribute('data-ts')||'';}
  }catch{}
}
function apply(d){
  if(d.lives!==undefined)bump('lives',d.lives);
  if(d.purrs!==undefined)bump('purrs',d.purrs);
  if(d.churus!==undefined)bump('churus',d.churus);
  if(d.hunts!==undefined)bump('hunts',d.hunts);
  if(d.gpu!==undefined)bump('gpu',d.gpu);
  if(d.tofu!==undefined)bump('tofu',d.tofu);
  if(d.leaf!==undefined)bump('leaf',d.leaf);
  const changed=(d.top!==undefined&&d.top!==rev.top)||(d.op!==undefined&&d.op!==rev.op);
  if(changed)refreshBody();
  if(d.note){fillTicker(d.note,true);say(d.note);}
  else if(changed)say('the figures changed.');
}
// WCAG 4.1.3: los saltos en vivo se anuncian a lectores de pantalla,
// con calma (nunca más de uno cada 3 segundos).
let lastSay=0;
function say(text){
  const el=document.getElementById('announcer');
  if(!el)return;
  const now=Date.now();
  if(now-lastSay<3000)return;
  lastSay=now;
  el.textContent=text;
}
if('EventSource' in window){
  const es=new EventSource('/api/live');
  es.onopen=function(){setLive(true,'live');};
  es.onerror=function(){setLive(false,'reconnecting…');};
  es.onmessage=function(ev){try{apply(JSON.parse(ev.data));}catch{}};
}else{
  setLive(false,'no SSE here');
}
// --- la charla ------------------------------------------------------------
form.addEventListener('submit',async e=>{
  e.preventDefault();
  const text=msg.value.trim();
  if(!text)return;
  turn('user',text);
  msg.value='';
  form.querySelector('button[type=submit]').disabled=true;
  pensar();
  try{
    const j=await post('/api/chat',{message:text});
    callar();
    turn('cat',j.reply||'prrrr.');
  }catch{ callar(); turn("cat","I can't hear myself. Try again."); }
  finally{ form.querySelector('button[type=submit]').disabled=false; }
});
// --- mimos: el botón y el propio gato -------------------------------------
async function pet(){
  purr.disabled=true;
  try{
    const j=await post('/api/purr');
    turn('cat',j.reply||'Prrrr.');
    if(typeof j.purrs==='number')bump('purrs',j.purrs);
  }catch{ turn("cat","You petted the air. miau."); }
  finally{ purr.disabled=false; }
}
purr.addEventListener('click',pet);
if(catface){
  catface.addEventListener('click',pet);
  catface.addEventListener('keydown',function(e){
    if(e.key==='Enter'||e.key===' '){e.preventDefault();pet();}
  });
}
churus.addEventListener('click',async()=>{
  churus.disabled=true;
  try{
    const j=await post('/api/churus');
    turn('cat',j.reply||'prrrr.');
    if(typeof j.churus==='number')bump('churus',j.churus);
  }catch{ turn("cat","The churu stayed in the air. miau."); }
  finally{ churus.disabled=false; }
});
// --- rarezas: parpadeo, mirada, burbuja, huellas ---------------------------
const eye=document.querySelector('.catface .eye');
let eyeBusy=false;
function eyeFlash(text,dur){
  if(!eye||eyeBusy||document.hidden||calmMotion)return;
  eyeBusy=true;
  const orig=eye.textContent;
  eye.textContent=text;
  setTimeout(function(){eye.textContent=orig;eyeBusy=false;},dur);
}
function blink(){
  eyeFlash('-.-',140);
  setTimeout(blink,2500+Math.random()*3000);
}
setTimeout(blink,2200);
// la mirada rara: levanta una ceja, o aprieta los ojos cada tanto
(function stareLoop(){
  setTimeout(function(){
    eyeFlash(Math.random()<.5?'o.O':'O.o',700);
    stareLoop();
  },9000+Math.random()*8000);
})();
if(catface&&!calmMotion){
  addEventListener('mousemove',function(e){
    const r=catface.getBoundingClientRect();
    const dx=(e.clientX-(r.left+r.width/2))/innerWidth;
    const dy=(e.clientY-(r.top+r.height/2))/innerHeight;
    catface.style.transform='rotate('+(dx*7).toFixed(2)+'deg) translate('+(dx*10).toFixed(1)+'px,'+(dy*8).toFixed(1)+'px)';
  },{passive:true});
}
const bubble=document.getElementById('bubble');
const mutters=[
  'the leaf is the best one. he checked.',
  'wednesday, probably.',
  'the tofu has layers. respect the layers.',
  'a nap is scheduled. the nap is mandatory.',
  'he named a zombie process gerald.',
  'the cursor moved. it was noted.',
  'bring churu next time.',
  'the disk is 43 percent secrets.',
  'the fridge hums in B flat.',
  'prrrr, quietly.'
];
function saySomething(text){
  if(!bubble||document.hidden)return;
  bubble.textContent=text;
  bubble.classList.add('show');
  setTimeout(function(){bubble.classList.remove('show');},3400);
}
setTimeout(function(){saySomething('you again. good.');},1600);
(function bubbleLoop(){
  setTimeout(function(){
    if(!document.hidden)saySomething(mutters[Math.floor(Math.random()*mutters.length)]);
    bubbleLoop();
  },6500+Math.random()*4500);
})();
// los sueños: si el gato duerme, sueña con la presa real de la noche.
// nada de fantasmas: lo que sueña tiene dueño y consta en el acta.
(function dreamCheck(){
  const face=document.querySelector('.catface');
  if(face&&face.dataset.mood==='sleep'){
    fetch('/api/gifts').then(function(r){return r.json();}).then(function(d){
      const k=d&&d.gifts&&d.gifts[0]&&d.gifts[0].kind;
      const dream=k==='gpu'?'dreaming of the GPU. it has more pins in there.'
        :k==='tofu'?'dreaming of the tofu. it has layers in there too.'
        :k==='leaf'?'dreaming of the leaf. but taller.':null;
      if(dream)setTimeout(function(){saySomething(dream);},5200);
    }).catch(function(){});
  }
})();
const realTitle=document.title;
addEventListener('blur',function(){document.title='( the cat noticed you left. he is fine. )';});
addEventListener('focus',function(){document.title=realTitle;});
let typed='';
function walkPaws(note){
  fillTicker(note,true);
  const layer=document.getElementById('paws');
  if(!layer||calmMotion)return;
  for(let i=0;i<6;i++){
    const s=document.createElement('span');
    s.className='paw';
    s.style.top=(35+Math.random()*50)+'%';
    s.style.animationDelay=(i*0.5)+'s';
    layer.appendChild(s);
    setTimeout(function(){s.remove();},5200);
  }
}
addEventListener('keydown',function(e){
  if(/^[a-z]$/i.test(e.key||'')){
    typed=(typed+e.key.toLowerCase()).slice(-4);
    if(typed==='meow'){typed='';walkPaws('someone typed meow. the cat allows it.');}
  }
});
// el gato también camina por su cuenta, sin que nadie lo pida
(function pawLoop(){
  setTimeout(function(){
    if(!document.hidden)walkPaws('the cat is walking somewhere important.');
    pawLoop();
  },30000+Math.random()*25000);
})();
// las burbujas de pensamiento: datos curiosos que Gatanás suelta por la
// guarida. misma disciplina que las huellas: capa muda, pointer-events none,
// reduced-motion off. el orden es rotativo (los cuatro temas alternados) y
// solo la posición es al azar, así toda ráfaga —y el video— muestra temas
// distintos. el dueño viaja dentro (— G.).
const factsLayer=document.getElementById('facts');
const FACTS=${JSON.stringify(FACTS)};
let factIdx=0;
function spawnFact(){
  if(!factsLayer||calmMotion||document.hidden)return;
  const f=FACTS[factIdx%FACTS.length];factIdx++;
  const s=document.createElement('span');
  s.className='fact';
  const b=document.createElement('b');
  b.textContent=f[0]+': ';
  s.appendChild(b);
  s.appendChild(document.createTextNode(f[1]+' — G.'));
  s.style.left=(3+Math.random()*55)+'%';
  s.style.top=(6+Math.random()*58)+'%';
  factsLayer.appendChild(s);
  requestAnimationFrame(function(){requestAnimationFrame(function(){s.classList.add('show');});});
  setTimeout(function(){s.classList.remove('show');},9000);
  setTimeout(function(){s.remove();},10800);
}
setTimeout(spawnFact,2600);
(function factsLoop(){
  setTimeout(function(){
    spawnFact();
    factsLoop();
  },15000+Math.random()*12000);
})();
`;
