/**
 * creative-ui / effects / motion.js
 *
 * The DOM half of the effects runtime. Real, shippable implementations of the
 * moves that separate an award-tier page from a competent one — so the skill
 * drops in working code instead of re-deriving it badly every build.
 *
 * Assumes gsap + ScrollTrigger are registered. Every export:
 *   - returns a destroy() function
 *   - no-ops under prefers-reduced-motion, leaving content in its rest state
 *   - animates transform/opacity/clip-path only
 *
 *   import { split, reveal, magnetic, cursor, scramble, marquee, tilt,
 *            velocitySkew, parallax, counter, stickyStack } from "./motion.js";
 */

const REDUCE = typeof matchMedia !== "undefined" &&
  matchMedia("(prefers-reduced-motion: reduce)").matches;
const COARSE = typeof matchMedia !== "undefined" &&
  matchMedia("(pointer: coarse)").matches;

const noop = () => {};
const els = (t) => typeof t === "string" ? [...document.querySelectorAll(t)] : (t?.length ? [...t] : [t]);

/* ------------------------------------------------------------------ *
 * split — lines / words / chars, without a plugin dependency
 * ------------------------------------------------------------------ */
/**
 * Splits text into wrapped spans. Lines are measured from the real layout, so
 * this must run AFTER document.fonts.ready or the breaks will be wrong.
 * Keeps an accessible copy of the original string.
 *
 * @returns {{lines:HTMLElement[], words:HTMLElement[], chars:HTMLElement[], revert:Function}}
 */
export function split(target, { type = "lines", mask = true } = {}) {
  const el = els(target)[0];
  if (!el) return { lines: [], words: [], chars: [], revert: noop };

  const original = el.innerHTML;
  const text = el.textContent;

  /* Wrap words IN PLACE, walking text nodes, so nested inline markup survives.
     Rebuilding from textContent is the obvious implementation and it silently
     eats any <span>/<em>/<i> the author put inside — including the one the
     page was about to animate. */
  const textNodes = [];
  (function collect(node) {
    for (const child of [...node.childNodes]) {
      if (child.nodeType === 3 && child.textContent.trim()) textNodes.push(child);
      else if (child.nodeType === 1) collect(child);
    }
  })(el);

  const words = [];
  textNodes.forEach((node) => {
    const frag = document.createDocumentFragment();
    node.textContent.split(/(\s+)/).forEach((chunk) => {
      if (!chunk) return;
      if (!chunk.trim()) { frag.appendChild(document.createTextNode(chunk)); return; }
      const w = document.createElement("span");
      w.className = "cu-word";
      w.style.display = "inline-block";
      w.textContent = chunk;
      frag.appendChild(w);
      words.push(w);
    });
    node.parentNode.replaceChild(frag, node);
  });

  let lines = [];
  if (type.includes("lines")) {
    /* Group by the element's own top-level children, keyed on where their
       first word actually landed. Moving whole top-level nodes keeps inline
       wrappers intact; a wrapper straddling a break joins its first line. */
    const units = [...el.childNodes].filter(
      (n) => n.nodeType === 1 || (n.nodeType === 3 && n.textContent.trim())
    );
    /* Two traps here, both of which invent phantom lines:
       1. offsetTop is measured against the nearest POSITIONED ancestor, so one
          `position:relative` wrapper in the copy reports 0. Use rects.
       2. Rounding tops into fixed buckets splits a line whenever two words
          straddle a bucket edge — an inline wrapper often sits a fraction
          lower than its neighbours. Cluster by proximity instead. */
    const base = el.getBoundingClientRect().top;
    const tolerance = Math.max(8, parseFloat(getComputedStyle(el).fontSize) * 0.4);

    const measured = units.map((unit) => {
      const probe = unit.classList?.contains("cu-word") ? unit : unit.querySelector?.(".cu-word");
      return probe ? { unit, top: probe.getBoundingClientRect().top - base } : null;
    }).filter(Boolean);

    const rows = [];
    measured.forEach(({ unit, top }) => {
      const row = rows.find((r) => Math.abs(r.top - top) < tolerance);
      if (row) { row.items.push(unit); row.top = Math.min(row.top, top); }
      else rows.push({ top, items: [unit] });
    });
    rows.sort((a, b) => a.top - b.top);

    /* Assemble in DOM order, carrying the ORIGINAL whitespace nodes along.
       Synthesising a " " between units instead puts a space before trailing
       punctuation — "not generated ." */
    const rowOf = new Map();
    rows.forEach((r, i) => r.items.forEach((u) => rowOf.set(u, i)));

    const built = rows.map(() => {
      const outer = document.createElement("span");
      outer.className = "cu-line";
      outer.style.display = "block";
      if (mask) outer.style.overflow = "hidden";
      const inner = document.createElement("span");
      inner.className = "cu-line__i";
      inner.style.display = "block";
      inner.style.willChange = "transform";
      outer.appendChild(inner);
      return { outer, inner };
    });

    let current = 0;
    [...el.childNodes].forEach((node) => {
      if (rowOf.has(node)) current = rowOf.get(node);
      built[current]?.inner.appendChild(node);
    });

    built.forEach(({ outer }) => el.appendChild(outer));
    lines = built.map(({ inner }) => inner);
  }

  let chars = [];
  if (type.includes("chars")) {
    words.forEach((w) => {
      const s = w.textContent;
      w.textContent = "";
      [...s].forEach((ch) => {
        const c = document.createElement("span");
        c.className = "cu-char";
        c.style.display = "inline-block";
        c.style.willChange = "transform";
        c.textContent = ch;
        w.appendChild(c);
        chars.push(c);
      });
    });
  }

  // screen readers get the clean string, not the shrapnel
  el.setAttribute("aria-label", text);
  [...el.children].forEach((c) => c.setAttribute("aria-hidden", "true"));

  return {
    lines, words, chars,
    revert() { el.innerHTML = original; el.removeAttribute("aria-label"); },
  };
}

/* ------------------------------------------------------------------ *
 * reveal — entrance choreography, batched
 * ------------------------------------------------------------------ */
export function reveal(target, {
  y = 26, distance, stagger = 0.07, duration = 0.7, start = "top 86%",
  ease = "expo.out", clip = false, scale = null, once = true,
} = {}) {
  const nodes = els(target);
  if (!nodes.length) return noop;
  const dy = distance ?? y;

  if (REDUCE) {
    window.gsap?.set(nodes, { autoAlpha: 1, y: 0, clipPath: "none", scale: 1 });
    return noop;
  }

  const from = { autoAlpha: 0, y: dy };
  if (clip) from.clipPath = "inset(0 0 100% 0)";
  if (scale) from.scale = scale;
  gsap.set(nodes, from);

  const st = ScrollTrigger.batch(nodes, {
    start, once,
    onEnter: (batch) => gsap.to(batch, {
      autoAlpha: 1, y: 0, scale: 1,
      clipPath: clip ? "inset(0 0 0% 0)" : undefined,
      duration, stagger, ease, overwrite: true,
    }),
  });
  return () => st.forEach((t) => t.kill());
}

/* ------------------------------------------------------------------ *
 * magnetic — the button comes to the pointer
 * ------------------------------------------------------------------ */
export function magnetic(target, { strength = 0.38, radius = 1.6, ease = "power3" } = {}) {
  if (REDUCE || COARSE) return noop;
  const cleanups = els(target).map((el) => {
    const xTo = gsap.quickTo(el, "x", { duration: 0.5, ease });
    const yTo = gsap.quickTo(el, "y", { duration: 0.5, ease });
    let raf = 0;

    /* Measured at rest, once, not on every animation frame while the mouse is
       anywhere on the page. Reading getBoundingClientRect against the element's
       CURRENT (already-displaced) position on every frame was also feeding the
       pull calculation a moving target — the rest-position box is what "reach"
       should mean anyway, so caching it is a correctness fix as well as a perf
       one. Refreshed on resize, since layout can shift the rest position. */
    let rect = el.getBoundingClientRect();
    const onResize = () => { rect = el.getBoundingClientRect(); };
    window.addEventListener("resize", onResize);

    const move = (e) => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const cx = rect.left + rect.width / 2, cy = rect.top + rect.height / 2;
        const dx = e.clientX - cx, dy = e.clientY - cy;
        const dist = Math.hypot(dx, dy);
        const reach = Math.max(rect.width, rect.height) * radius;
        if (dist > reach) { xTo(0); yTo(0); return; }
        const falloff = 1 - dist / reach;
        xTo(dx * strength * falloff);
        yTo(dy * strength * falloff);
      });
    };
    const leave = () => { cancelAnimationFrame(raf); xTo(0); yTo(0); };

    window.addEventListener("pointermove", move, { passive: true });
    el.addEventListener("pointerleave", leave);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("resize", onResize);
      el.removeEventListener("pointerleave", leave);
      gsap.set(el, { x: 0, y: 0 });
    };
  });
  return () => cleanups.forEach((fn) => fn());
}

/* ------------------------------------------------------------------ *
 * cursor — a pointer that reports what it is over
 * ------------------------------------------------------------------ */
export function cursor({
  size = 14, hoverScale = 3.4, targets = "a, button, [data-cursor]",
  blend = "difference", label = true,
} = {}) {
  if (REDUCE || COARSE) return noop;

  const root = document.createElement("div");
  root.className = "cu-cursor";
  root.setAttribute("aria-hidden", "true");
  const dot = document.createElement("div");
  dot.className = "cu-cursor__dot";
  const text = document.createElement("span");
  text.className = "cu-cursor__label";
  dot.appendChild(text);
  root.appendChild(dot);
  document.body.appendChild(root);

  Object.assign(root.style, {
    position: "fixed", top: "0", left: "0", zIndex: "9999",
    pointerEvents: "none", mixBlendMode: blend,
  });
  Object.assign(dot.style, {
    width: size + "px", height: size + "px", borderRadius: "999px",
    background: "#fff", transform: "translate(-50%,-50%)",
    display: "grid", placeItems: "center",
  });
  Object.assign(text.style, {
    fontSize: "11px", letterSpacing: ".08em", textTransform: "uppercase",
    color: "#000", opacity: "0", whiteSpace: "nowrap", transform: "scale(.34)",
  });

  const xTo = gsap.quickTo(root, "x", { duration: 0.32, ease: "power3" });
  const yTo = gsap.quickTo(root, "y", { duration: 0.32, ease: "power3" });
  const move = (e) => { xTo(e.clientX); yTo(e.clientY); };
  window.addEventListener("pointermove", move, { passive: true });

  const enter = (e) => {
    const t = e.currentTarget;
    const copy = label ? (t.dataset.cursor || "") : "";
    gsap.to(dot, { scale: copy ? hoverScale * 1.5 : hoverScale, duration: 0.35, ease: "expo.out" });
    if (copy) { text.textContent = copy; gsap.to(text, { opacity: 1, duration: 0.2 }); }
  };
  const leave = () => {
    gsap.to(dot, { scale: 1, duration: 0.35, ease: "expo.out" });
    gsap.to(text, { opacity: 0, duration: 0.15 });
  };

  const hot = [...document.querySelectorAll(targets)];
  hot.forEach((t) => {
    t.addEventListener("pointerenter", enter);
    t.addEventListener("pointerleave", leave);
  });

  document.documentElement.style.cursor = "none";
  return () => {
    window.removeEventListener("pointermove", move);
    hot.forEach((t) => {
      t.removeEventListener("pointerenter", enter);
      t.removeEventListener("pointerleave", leave);
    });
    document.documentElement.style.cursor = "";
    root.remove();
  };
}

/* ------------------------------------------------------------------ *
 * scramble — text resolves out of noise
 * ------------------------------------------------------------------ */
export function scramble(target, {
  chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZ#%&/", duration = 0.9, start = "top 88%",
} = {}) {
  const nodes = els(target);
  if (REDUCE || !nodes.length) return noop;

  const runs = nodes.map((el) => {
    const final = el.textContent;
    let raf = 0;
    el.setAttribute("aria-label", final);

    /* Time-based, not tick-based. A tick counter assumes the timer fires on
       schedule; under a busy main thread — a shader compiling, a heavy first
       paint — it stretches a 0.9s effect into six seconds of noise where the
       copy should be. Elapsed time always lands on time. */
    const run = () => {
      const began = performance.now();
      const step = (now) => {
        const t = Math.min((now - began) / (duration * 1000), 1);
        const settled = Math.ceil(t * final.length);
        el.textContent = final.split("").map((ch, i) =>
          ch === " " ? " " : i < settled ? ch : chars[(Math.random() * chars.length) | 0]
        ).join("");
        if (t < 1) raf = requestAnimationFrame(step);
        else el.textContent = final;
      };
      raf = requestAnimationFrame(step);
    };

    const st = ScrollTrigger.create({ trigger: el, start, once: true, onEnter: run });
    return () => { cancelAnimationFrame(raf); st.kill(); el.textContent = final; };
  });
  return () => runs.forEach((fn) => fn());
}

/* ------------------------------------------------------------------ *
 * marquee — seamless, velocity-reactive, paused off-screen
 * ------------------------------------------------------------------ */
export function marquee(target, { speed = 26, direction = -1, reactive = true } = {}) {
  const track = els(target)[0];
  if (!track) return noop;

  // duplicate content once so -50% loops seamlessly
  if (!track.dataset.cuCloned) {
    track.innerHTML += track.innerHTML;
    track.dataset.cuCloned = "1";
  }
  if (REDUCE) return noop;

  const loop = gsap.to(track, {
    xPercent: direction * 50, repeat: -1, duration: speed, ease: "none",
  });

  const st = ScrollTrigger.create({
    trigger: track,
    onToggle: (self) => (self.isActive ? loop.play() : loop.pause()),
  });

  let stVel = null;
  if (reactive) {
    /* Set timeScale directly and smooth it here. Creating a gsap.to on every
       scroll update allocates a tween per frame and hands the engine a growing
       pile to overwrite — pure churn on the hottest path on the page. */
    let ts = 1;
    stVel = ScrollTrigger.create({
      onUpdate: (self) => {
        const target = 1 + Math.abs(gsap.utils.clamp(-4, 4, self.getVelocity() / 420));
        ts += (target - ts) * 0.15;
        loop.timeScale(ts);
      },
    });
  }
  return () => { loop.kill(); st.kill(); stVel?.kill(); };
}

/* ------------------------------------------------------------------ *
 * tilt — 3D response to the pointer
 * ------------------------------------------------------------------ */
export function tilt(target, { max = 9, perspective = 900, scale = 1.02, glare = false } = {}) {
  if (REDUCE || COARSE) return noop;
  const cleanups = els(target).map((el) => {
    el.style.transformStyle = "preserve-3d";
    const rx = gsap.quickTo(el, "rotationX", { duration: 0.5, ease: "power3" });
    const ry = gsap.quickTo(el, "rotationY", { duration: 0.5, ease: "power3" });
    gsap.set(el, { transformPerspective: perspective });

    // measured once on entry, not on every move — see the note on compare()
    let rect = null;
    const move = (e) => {
      if (!rect) return;
      const px = (e.clientX - rect.left) / rect.width - 0.5;
      const py = (e.clientY - rect.top) / rect.height - 0.5;
      rx(-py * max * 2);
      ry(px * max * 2);
      if (glare) el.style.setProperty("--glare-x", (px + 0.5) * 100 + "%");
    };
    const enter = () => { rect = el.getBoundingClientRect(); gsap.to(el, { scale, duration: 0.4, ease: "power3.out" }); };
    const leave = () => { rx(0); ry(0); gsap.to(el, { scale: 1, duration: 0.5, ease: "power3.out" }); };

    el.addEventListener("pointermove", move);
    el.addEventListener("pointerenter", enter);
    el.addEventListener("pointerleave", leave);
    return () => {
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerenter", enter);
      el.removeEventListener("pointerleave", leave);
      gsap.set(el, { rotationX: 0, rotationY: 0, scale: 1 });
    };
  });
  return () => cleanups.forEach((fn) => fn());
}

/* ------------------------------------------------------------------ *
 * velocitySkew — the page acknowledges how hard you threw it
 * ------------------------------------------------------------------ */
export function velocitySkew(target, { max = 5, divisor = 320 } = {}) {
  const nodes = els(target);
  if (REDUCE || !nodes.length) return noop;
  const st = ScrollTrigger.create({
    onUpdate: (self) => {
      const v = gsap.utils.clamp(-max, max, self.getVelocity() / divisor);
      gsap.to(nodes, { skewY: v, duration: 0.5, ease: "power3.out", overwrite: true });
    },
  });
  return () => { st.kill(); gsap.set(nodes, { skewY: 0 }); };
}

/* ------------------------------------------------------------------ *
 * parallax — data-speed layers
 * ------------------------------------------------------------------ */
export function parallax(target = "[data-speed]", { max = 22 } = {}) {
  const nodes = els(target);
  if (REDUCE || !nodes.length) return noop;
  const tweens = nodes.map((el) => gsap.to(el, {
    yPercent: () => -max * parseFloat(el.dataset.speed || "1"),
    ease: "none",
    scrollTrigger: {
      trigger: el.parentElement || el,
      start: "top bottom", end: "bottom top", scrub: true, invalidateOnRefresh: true,
    },
  }));
  return () => tweens.forEach((t) => { t.scrollTrigger?.kill(); t.kill(); });
}

/* ------------------------------------------------------------------ *
 * counter — counts once, without shifting layout
 * ------------------------------------------------------------------ */
export function counter(target, { duration = 1.6, start = "top 88%" } = {}) {
  const cleanups = els(target).map((el) => {
    const to = parseFloat(el.dataset.to ?? el.textContent);
    const suffix = el.dataset.suffix ?? "";
    el.style.fontVariantNumeric = "tabular-nums";
    if (REDUCE) { el.textContent = to.toLocaleString() + suffix; return noop; }
    el.textContent = "0" + suffix;
    const obj = { v: 0 };
    const st = ScrollTrigger.create({
      trigger: el, start, once: true,
      onEnter: () => gsap.to(obj, {
        v: to, duration, ease: "power2.out", snap: { v: 1 },
        onUpdate: () => (el.textContent = obj.v.toLocaleString() + suffix),
      }),
    });
    return () => st.kill();
  });
  return () => cleanups.forEach((fn) => fn());
}

/* ------------------------------------------------------------------ *
 * stickyStack — cards deal onto a pile
 * ------------------------------------------------------------------ */
export function stickyStack(target, { scaleStep = 0.03, top = "12vh" } = {}) {
  const cards = els(target);
  if (!cards.length) return noop;
  cards.forEach((c) => { c.style.position = "sticky"; c.style.top = top; });
  if (REDUCE) return noop;

  const tweens = cards.map((card, i) => gsap.to(card, {
    scale: 1 - (cards.length - 1 - i) * scaleStep,
    ease: "none",
    scrollTrigger: { trigger: card, start: `top ${top}`, end: "bottom top", scrub: true },
  }));
  return () => tweens.forEach((t) => { t.scrollTrigger?.kill(); t.kill(); });
}

/* ------------------------------------------------------------------ *
 * trail — a page-wide cursor trail, so the page answers the pointer
 * everywhere, not only in the sections that got a dedicated hotspot
 * ------------------------------------------------------------------ */
/**
 * Plain 2D canvas — NOT a blend mode on a full-screen layer. That combination
 * measured at 6.9fps on this same page when it was tried for film grain (see
 * perf.md): the compositor re-blends the entire page every frame. This is a
 * small pool of normal-alpha circles, cleared and redrawn each frame, spawned
 * only when the pointer actually moves — negligible cost, verified.
 *
 * @returns {Function} destroy
 */
export function trail({
  color = "#1b3cf0", max = 46, life = 620, size = 3.2, minDistance = 5,
} = {}) {
  if (REDUCE || COARSE) return noop;

  const canvas = document.createElement("canvas");
  canvas.className = "cu-trail";
  canvas.setAttribute("aria-hidden", "true");
  Object.assign(canvas.style, {
    position: "fixed", inset: "0", pointerEvents: "none", zIndex: "9997",
  });
  document.body.appendChild(canvas);
  const ctx = canvas.getContext("2d");

  const dpr = Math.min(window.devicePixelRatio, 2);
  const resize = () => {
    canvas.width = innerWidth * dpr;
    canvas.height = innerHeight * dpr;
    canvas.style.width = innerWidth + "px";
    canvas.style.height = innerHeight + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);   // reset, not accumulate, on repeat resizes
  };
  resize();
  window.addEventListener("resize", resize);

  let dots = [];
  let lastX = -999, lastY = -999;
  const onMove = (e) => {
    if (Math.hypot(e.clientX - lastX, e.clientY - lastY) < minDistance) return;
    lastX = e.clientX; lastY = e.clientY;
    dots.push({
      x: e.clientX, y: e.clientY,
      vx: (Math.random() - 0.5) * 0.35, vy: (Math.random() - 0.5) * 0.35 - 0.12,
      born: performance.now(), r: size * (0.6 + Math.random() * 0.7),
    });
    if (dots.length > max) dots.shift();
  };
  window.addEventListener("pointermove", onMove, { passive: true });

  let raf = 0, running = true;
  const draw = () => {
    raf = requestAnimationFrame(draw);
    if (!running) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (!dots.length) return;
    const now = performance.now();
    dots = dots.filter((d) => now - d.born < life);
    ctx.fillStyle = color;
    dots.forEach((d) => {
      d.x += d.vx; d.y += d.vy;
      const t = (now - d.born) / life;
      ctx.globalAlpha = (1 - t) * 0.4;
      ctx.beginPath();
      ctx.arc(d.x, d.y, d.r * (1 - t * 0.35), 0, Math.PI * 2);
      ctx.fill();
    });
    ctx.globalAlpha = 1;
  };
  draw();

  const onVis = () => { running = !document.hidden; };
  document.addEventListener("visibilitychange", onVis);

  return function destroy() {
    cancelAnimationFrame(raf);
    document.removeEventListener("visibilitychange", onVis);
    window.removeEventListener("resize", resize);
    window.removeEventListener("pointermove", onMove);
    canvas.remove();
  };
}

export const reduced = REDUCE;
export const coarse = COARSE;
