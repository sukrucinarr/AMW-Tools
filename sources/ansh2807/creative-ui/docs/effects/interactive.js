/**
 * creative-ui / effects / interactive.js
 *
 * Devices the visitor drives. Where motion.js choreographs, this file responds:
 * a drag comparison, a spotlight, a self-typing terminal, an odometer, a
 * drag-with-inertia rail, a header that gets out of the way.
 *
 * Same contract as the rest of the runtime: every export returns destroy(),
 * degrades to a complete readable rest state under prefers-reduced-motion, and
 * every pointer device has a keyboard and touch answer. A device only a mouse
 * can operate is not a device, it is a decoration with a bug.
 */

const REDUCE = typeof matchMedia !== "undefined" &&
  matchMedia("(prefers-reduced-motion: reduce)").matches;
const COARSE = typeof matchMedia !== "undefined" &&
  matchMedia("(pointer: coarse)").matches;

const noop = () => {};
const els = (t) => typeof t === "string" ? [...document.querySelectorAll(t)] : (t?.length ? [...t] : [t]);
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

/* ------------------------------------------------------------------ *
 * compare — a draggable before/after divider
 * ------------------------------------------------------------------ */
/**
 * Expects: .cu-compare > [data-before], [data-after], and an optional
 * [data-handle]. The AFTER layer is clipped; both layers stay in the DOM and
 * both are readable, so nothing is hidden from assistive tech.
 */
export function compare(target, { start = 0.5, label = "Comparison slider" } = {}) {
  const roots = els(target);
  if (!roots.length) return noop;

  const cleanups = roots.map((root) => {
    const after = root.querySelector("[data-after]");
    const handle = root.querySelector("[data-handle]");
    if (!after) return noop;

    let p = clamp(start, 0, 1);

    /* GSAP owns the write when it's on the page: quickTo eases toward the
       pointer instead of snapping 1:1, which reads as weighted rather than
       rigid, and it batches the actual style write to its own ticker instead
       of applying once per raw pointer event. Falls back to an instant,
       unthrottled write so the slider still works with no animation library
       loaded at all — dragging is content, not decoration. */
    const setP = window.gsap
      ? gsap.quickTo(root, "--p", { duration: 0.28, ease: "power3" })
      : (v) => root.style.setProperty("--p", v);

    const apply = () => {
      setP(p);
      handle?.setAttribute("aria-valuenow", Math.round(p * 100));
    };
    root.style.setProperty("--p", p);   // first paint is instant; only drags ease
    handle?.setAttribute("aria-valuenow", Math.round(p * 100));

    if (handle) {
      handle.setAttribute("role", "slider");
      handle.setAttribute("aria-label", label);
      handle.setAttribute("aria-valuemin", "0");
      handle.setAttribute("aria-valuemax", "100");
      handle.tabIndex = 0;
    }

    /* The box is measured once, at the start of a drag, not on every move.
       getBoundingClientRect forces a synchronous layout read; calling it on
       every raw pointermove event — which can fire well past 60/sec — is
       what made this slider (and the rest of the page, since the read isn't
       scoped to this element once pointer capture is set) drop to single
       digits of fps while dragging. The box doesn't move mid-drag. */
    let rect = null;
    let dragging = false;
    const fromEvent = (e) => {
      p = clamp((e.clientX - rect.left) / rect.width, 0, 1);
      apply();
    };

    const down = (e) => {
      dragging = true;
      rect = root.getBoundingClientRect();
      root.setPointerCapture?.(e.pointerId);
      root.classList.add("is-dragging");
      fromEvent(e);
    };
    const move = (e) => { if (dragging) fromEvent(e); };
    const up = (e) => {
      dragging = false;
      root.classList.remove("is-dragging");
      root.releasePointerCapture?.(e.pointerId);
    };

    // the whole surface is the control: dragging only a 40px handle is a chore
    root.addEventListener("pointerdown", down);
    root.addEventListener("pointermove", move);
    root.addEventListener("pointerup", up);
    root.addEventListener("pointercancel", up);

    const key = (e) => {
      const step = e.shiftKey ? 0.1 : 0.02;
      if (e.key === "ArrowLeft")  { p = clamp(p - step, 0, 1); apply(); e.preventDefault(); }
      if (e.key === "ArrowRight") { p = clamp(p + step, 0, 1); apply(); e.preventDefault(); }
      if (e.key === "Home")       { p = 0; apply(); e.preventDefault(); }
      if (e.key === "End")        { p = 1; apply(); e.preventDefault(); }
    };
    handle?.addEventListener("keydown", key);

    return () => {
      root.removeEventListener("pointerdown", down);
      root.removeEventListener("pointermove", move);
      root.removeEventListener("pointerup", up);
      root.removeEventListener("pointercancel", up);
      handle?.removeEventListener("keydown", key);
    };
  });
  return () => cleanups.forEach((fn) => fn());
}

/* ------------------------------------------------------------------ *
 * spotlight — the pointer lights the surface
 * ------------------------------------------------------------------ */
/**
 * Writes --mx/--my (px) and --on (0..1) on the element. The CSS decides what to
 * do with them. Enhancement only: with no pointer, reduced motion, or no JS,
 * --on stays 0 and the surface must already be fully legible.
 */
export function spotlight(target, { ease = 0.14 } = {}) {
  const nodes = els(target);
  if (REDUCE || COARSE || !nodes.length) return noop;

  const cleanups = nodes.map((el) => {
    let raf = 0, on = 0, tx = 0, ty = 0, x = 0, y = 0, active = false;

    const loop = () => {
      x += (tx - x) * ease;
      y += (ty - y) * ease;
      on += ((active ? 1 : 0) - on) * 0.1;
      el.style.setProperty("--mx", x.toFixed(1) + "px");
      el.style.setProperty("--my", y.toFixed(1) + "px");
      el.style.setProperty("--on", on.toFixed(3));
      if (on > 0.001 || active) raf = requestAnimationFrame(loop);
      else { el.style.setProperty("--on", "0"); raf = 0; }
    };

    // measured once on entry, not on every move — see the note on compare()
    let rect = null;
    const move = (e) => {
      if (!rect) return;
      tx = e.clientX - rect.left;
      ty = e.clientY - rect.top;
      if (!raf) { x = tx; y = ty; raf = requestAnimationFrame(loop); }
    };
    const enter = () => { rect = el.getBoundingClientRect(); active = true; if (!raf) raf = requestAnimationFrame(loop); };
    const leave = () => { active = false; if (!raf) raf = requestAnimationFrame(loop); };
    const onResize = () => { if (active) rect = el.getBoundingClientRect(); };

    el.addEventListener("pointermove", move, { passive: true });
    el.addEventListener("pointerenter", enter);
    el.addEventListener("pointerleave", leave);
    window.addEventListener("resize", onResize);

    return () => {
      cancelAnimationFrame(raf);
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerenter", enter);
      el.removeEventListener("pointerleave", leave);
      window.removeEventListener("resize", onResize);
      el.style.removeProperty("--on");
    };
  });
  return () => cleanups.forEach((fn) => fn());
}

/* ------------------------------------------------------------------ *
 * typewriter — a transcript that types itself
 * ------------------------------------------------------------------ */
/**
 * Types the element's existing lines. Reads from [data-line] children so the
 * real text ships in the HTML — a typewriter built from a JS string array is
 * invisible to search engines and to anyone with JS off.
 */
export function typewriter(target, { cps = 55, lineGap = 220, start = "top 78%" } = {}) {
  const roots = els(target);
  if (!roots.length) return noop;

  const cleanups = roots.map((root) => {
    const lines = [...root.querySelectorAll("[data-line]")];
    if (!lines.length) return noop;

    const texts = lines.map((l) => l.textContent);
    if (REDUCE) return noop;             // leave the transcript fully printed

    lines.forEach((l, i) => { l.textContent = ""; l.style.visibility = i ? "hidden" : "visible"; });
    root.setAttribute("aria-busy", "true");

    let raf = 0, done = false;

    const run = () => {
      let i = 0, began = performance.now(), gapUntil = 0;
      const step = (now) => {
        if (i >= lines.length) {
          root.removeAttribute("aria-busy");
          root.classList.add("is-typed");
          done = true;
          return;
        }
        if (now < gapUntil) { raf = requestAnimationFrame(step); return; }

        const el = lines[i];
        el.style.visibility = "visible";
        const full = texts[i];
        const chars = Math.floor(((now - began) / 1000) * cps);

        el.textContent = full.slice(0, chars);
        if (chars >= full.length) {
          el.textContent = full;
          i++;
          began = now;
          gapUntil = now + lineGap;
        }
        raf = requestAnimationFrame(step);
      };
      raf = requestAnimationFrame(step);
    };

    const st = ScrollTrigger.create({ trigger: root, start, once: true, onEnter: run });

    return () => {
      cancelAnimationFrame(raf);
      st.kill();
      if (!done) lines.forEach((l, i) => { l.textContent = texts[i]; l.style.visibility = "visible"; });
    };
  });
  return () => cleanups.forEach((fn) => fn());
}

/* ------------------------------------------------------------------ *
 * odometer — digits roll into place
 * ------------------------------------------------------------------ */
export function odometer(target, { duration = 1.5, start = "top 88%" } = {}) {
  const nodes = els(target);
  if (!nodes.length) return noop;

  const cleanups = nodes.map((el) => {
    const finalText = (el.dataset.to ?? el.textContent).trim();
    el.setAttribute("aria-label", finalText);

    if (REDUCE) { el.textContent = finalText; return noop; }

    // one rolling column per digit; non-digits stay put
    el.textContent = "";
    el.style.display = "inline-flex";
    el.style.alignItems = "baseline";
    el.style.fontVariantNumeric = "tabular-nums";

    const cols = [];
    [...finalText].forEach((ch) => {
      if (!/\d/.test(ch)) {
        const s = document.createElement("span");
        s.textContent = ch;
        s.setAttribute("aria-hidden", "true");
        el.appendChild(s);
        return;
      }
      const win = document.createElement("span");
      win.setAttribute("aria-hidden", "true");
      Object.assign(win.style, { display: "inline-block", overflow: "hidden", height: "1em", lineHeight: "1" });
      const strip = document.createElement("span");
      Object.assign(strip.style, { display: "block", willChange: "transform" });
      /* 0-9 twice, so the digit can roll a full cycle before landing */
      for (let pass = 0; pass < 2; pass++) {
        for (let d = 0; d <= 9; d++) {
          const g = document.createElement("span");
          Object.assign(g.style, { display: "block", height: "1em", lineHeight: "1" });
          g.textContent = String(d);
          strip.appendChild(g);
        }
      }
      win.appendChild(strip);
      el.appendChild(win);
      cols.push({ strip, target: Number(ch) });
    });

    const st = ScrollTrigger.create({
      trigger: el, start, once: true,
      /* yPercent is a share of the STRIP's height, not of one digit. With 20
         digits stacked, one digit is 5%. Landing on d after a full cycle is
         -(10 + d) * 5 — using -d * 100 moves the strip ten times too far and
         parks it past its own end, which renders as an empty box. */
      onEnter: () => cols.forEach((c, i) => {
        gsap.fromTo(c.strip,
          { yPercent: 0 },
          { yPercent: -(10 + c.target) * 5, duration, ease: "expo.out", delay: i * 0.07 });
      }),
    });

    return () => { st.kill(); el.textContent = finalText; };
  });
  return () => cleanups.forEach((fn) => fn());
}

/* ------------------------------------------------------------------ *
 * dragScroll — a rail you can throw
 * ------------------------------------------------------------------ */
export function dragScroll(target, { friction = 0.92, wheel = true } = {}) {
  const track = els(target)[0];
  if (!track) return noop;
  const viewport = track.parentElement;
  if (!viewport) return noop;

  viewport.style.cursor = "grab";
  viewport.style.touchAction = "pan-y";

  let x = 0, vx = 0, raf = 0, dragging = false, lastX = 0, max = 0;

  const measure = () => { max = Math.max(0, track.scrollWidth - viewport.clientWidth); };
  measure();
  window.addEventListener("resize", measure);

  const render = () => {
    if (!dragging) {
      vx *= friction;
      x = clamp(x + vx, -max, 0);
      if (Math.abs(vx) < 0.05) { vx = 0; raf = 0; gsap.set(track, { x }); return; }
    }
    gsap.set(track, { x });
    raf = requestAnimationFrame(render);
  };
  const kick = () => { if (!raf) raf = requestAnimationFrame(render); };

  const down = (e) => {
    dragging = true; vx = 0; lastX = e.clientX;
    viewport.style.cursor = "grabbing";
    viewport.setPointerCapture?.(e.pointerId);
    kick();
  };
  const move = (e) => {
    if (!dragging) return;
    const dx = e.clientX - lastX;
    lastX = e.clientX;
    vx = dx;
    x = clamp(x + dx, -max, 0);
  };
  const up = (e) => {
    dragging = false;
    viewport.style.cursor = "grab";
    viewport.releasePointerCapture?.(e.pointerId);
    kick();
  };

  const onWheel = (e) => {
    if (Math.abs(e.deltaX) < Math.abs(e.deltaY)) return;  // vertical belongs to the page
    e.preventDefault();
    x = clamp(x - e.deltaX, -max, 0);
    kick();
  };

  viewport.addEventListener("pointerdown", down);
  viewport.addEventListener("pointermove", move);
  viewport.addEventListener("pointerup", up);
  viewport.addEventListener("pointercancel", up);
  if (wheel) viewport.addEventListener("wheel", onWheel, { passive: false });

  // keyboard: the rail is content, and content must be reachable without a mouse
  viewport.tabIndex = 0;
  const key = (e) => {
    const step = viewport.clientWidth * 0.6;
    if (e.key === "ArrowRight") { x = clamp(x - step, -max, 0); kick(); e.preventDefault(); }
    if (e.key === "ArrowLeft")  { x = clamp(x + step, -max, 0); kick(); e.preventDefault(); }
  };
  viewport.addEventListener("keydown", key);

  return () => {
    cancelAnimationFrame(raf);
    window.removeEventListener("resize", measure);
    viewport.removeEventListener("pointerdown", down);
    viewport.removeEventListener("pointermove", move);
    viewport.removeEventListener("pointerup", up);
    viewport.removeEventListener("pointercancel", up);
    viewport.removeEventListener("wheel", onWheel);
    viewport.removeEventListener("keydown", key);
    viewport.style.cursor = "";
    gsap.set(track, { x: 0 });
  };
}

/* ------------------------------------------------------------------ *
 * stickyHeader — gets out of the way going down, returns going up
 * ------------------------------------------------------------------ */
export function stickyHeader(target, { threshold = 140, velocitySource = null } = {}) {
  const header = els(target)[0];
  if (!header) return noop;

  let last = 0, hidden = false;
  const set = (h) => {
    if (h === hidden) return;
    hidden = h;
    header.classList.toggle("is-hidden", h);
    if (!REDUCE) gsap.to(header, { yPercent: h ? -110 : 0, duration: 0.45, ease: "power3.out", overwrite: true });
  };

  const read = () => {
    const y = velocitySource ? velocitySource() : window.scrollY;
    set(y > last && y > threshold);
    last = y;
  };

  let ticking = false;
  const onScroll = () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => { read(); ticking = false; });
  };
  window.addEventListener("scroll", onScroll, { passive: true });

  return () => {
    window.removeEventListener("scroll", onScroll);
    gsap.set(header, { yPercent: 0 });
    header.classList.remove("is-hidden");
  };
}

export const reduced = REDUCE;
export const coarse = COARSE;
