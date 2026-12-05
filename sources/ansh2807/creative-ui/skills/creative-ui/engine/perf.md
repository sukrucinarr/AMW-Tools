# Performance, accessibility, and cleanup

Motion is the easiest way to make a fast page feel slow. These are the
constraints that keep it from happening.

## Budget

| Metric | Target |
|---|---|
| LCP | < 2.0s on 4G, and the LCP element is **painted, not animated in** |
| CLS | 0. Every image and embed has `width`/`height` or `aspect-ratio` |
| INP | < 200ms. No long tasks in a scroll handler |
| JS on a landing page | < 200kb gzipped without 3D, < 500kb with |
| Fonts | 2 families, 3-4 weights total, `woff2`, `font-display: swap`, preloaded |
| Hero media | < 1MB image, < 3MB video, poster always |
| Frame budget | 16.6ms. Under scroll, everything must be transform/opacity |

## The composited-property rule

Only these animate without layout or paint work:

- `transform` (`translate`, `scale`, `rotate`)
- `opacity`
- `filter` and `backdrop-filter` (paint-only, but GPU-heavy — cap the count)
- `clip-path` (composited in current browsers; still cheaper than layout)

Everything else — `width`, `height`, `top`, `left`, `right`, `bottom`, `margin`,
`padding`, `font-size`, `border-width`, `box-shadow` — triggers layout or paint
per frame. Animating them in a scroll-linked tween is the number one cause of
"why is this janky."

Substitutions that actually work:

| Instead of | Use |
|---|---|
| `width` / `height` | `scaleX` / `scaleY`, or `clip-path: inset()` |
| `top` / `left` | `translate3d()` |
| `box-shadow` | a pseudo-element with the shadow, animate its `opacity` |
| `background-position` | `translate` on an oversized child |
| `border-width` | `outline` or an inset `box-shadow` toggled, not tweened |

`will-change: transform` on elements about to animate — **added before, removed
after**. Leaving it on 40 elements permanently costs more memory than it saves.

## Reduced motion — the branch, not the mute

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
```

That global reset is the floor, not the whole answer. JS-driven motion needs its
own branch:

```js
const reduce = matchMedia("(prefers-reduced-motion: reduce)");

function build() {
  if (reduce.matches) {
    gsap.set("[data-reveal]", { autoAlpha: 1, y: 0, clipPath: "none" });
    return;                       // no Lenis, no scrub, no pins
  }
  // full motion build
}
build();
reduce.addEventListener("change", () => location.reload());
```

Requirements under reduced motion:

- Every piece of content is visible and reachable. **A blank page is a bug.**
- No smooth scroll (do not instantiate Lenis at all).
- No scrubbed video, no parallax, no autoplaying loops.
- Pinned sections either unpin into normal flow, or pin without internal motion.
- 3D falls back to a static render, not an empty canvas.

Test it for real: Windows Settings > Accessibility > Visual effects > Animation
effects off; macOS System Settings > Accessibility > Display > Reduce motion; or
DevTools > Rendering > Emulate CSS prefers-reduced-motion.

## Accessibility around motion

- Focus must stay visible during and after any animation. An element that
  animates in with `opacity: 0` and never reaches 1 because its trigger did not
  fire is a keyboard trap for its contents.
- Scroll-hijacking (Observer-driven section snapping) must keep keyboard paging,
  `Home`/`End`, and anchor links working.
- `aria-hidden` on decorative canvases and SVG.
- Split text: keep an accessible copy. `SplitText` preserves the readable string
  in current versions, but verify with a screen reader if you split characters.
- Autoplaying video: `muted playsinline`, and a visible pause control if it runs
  longer than 5 seconds.
- Never animate anything that flashes more than 3 times per second.

## Cleanup checklist

Every one of these leaks in an SPA and shows up as "the site gets slower the
longer I browse":

```js
ScrollTrigger.getAll().forEach((t) => t.kill());
ctx.revert();                 // gsap.context
mm.revert();                  // gsap.matchMedia
lenis.destroy();
observer.kill();              // GSAP Observer
io.disconnect();              // IntersectionObserver
cancelAnimationFrame(raf);
renderer.dispose();           // three.js, plus geometry/material/texture traverse
removeEventListener("resize", onResize);
```

In React: `useGSAP` handles GSAP, R3F handles Three.js, `ReactLenis` handles
Lenis. Anything you wired by hand, you unwire by hand.

## Loading order that keeps LCP honest

1. Critical CSS inline, including the token floor and the hero's rest state.
2. Hero text and image in the initial HTML. **Not** `opacity: 0` awaiting JS —
   if JS fails or is slow, the LCP element never paints.
3. Fonts preloaded, `font-display: swap`, and `document.fonts.ready` triggers
   the split-text pass and `ScrollTrigger.refresh()`.
4. Animation libraries deferred / dynamically imported.
5. Below-fold images `loading="lazy" decoding="async"`.
6. 3D and heavy media after first paint, behind an IntersectionObserver, gated
   on `navigator.connection?.saveData !== true`.

The FOUC-avoidance pattern that does not break LCP: add a `js` class on
`<html>` from an inline script, and only hide reveal elements under `.js`:

```html
<script>document.documentElement.classList.add("js")</script>
<style>.js [data-reveal]{opacity:0}</style>
```

No JS, no hidden content.

## The four things that actually cost scroll frames

Measured on this repo's own page, scrolling the full document, best of three
runs, identical conditions. The page went **27.9 fps to 45.7 fps** by fixing
these — long frames (>50ms) dropped from 8 to 2.

### 1. A blend mode on a full-screen fixed layer

The single most expensive thing you can add to a page for free. A film-grain
overlay as `position: fixed` + `mix-blend-mode: multiply` forces the compositor
to re-blend **the entire page** on every frame of every scroll. It measured at
**6.9 fps**.

Grain does not need to animate, and it does not need to blend. Bake one noise
tile to a data URI, tile it as a plain `background-image` on a fixed layer, no
blend mode. Zero per-frame cost after first paint, and nobody can tell.

### 2. A second WebGL context

Two shader grounds on one page cost **25% of the frame rate** (37.7 to 47.3 fps
when the second was removed) even though it was gated off-screen. Every live
context is another render loop and another command stream.

**One context per page** unless a second genuinely earns it. A layered CSS
radial-gradient ground is indistinguishable from a static shader and costs
nothing. Reserve the GPU for the one surface that actually moves.

Gate what remains on `threshold: 0.08`, not `0` — at zero, a layer starts
rendering when a single pixel enters, so two of them overlap through the middle
of a scroll.

### 3. Geometry detail nobody can see

`IcosahedronGeometry(r, 48)` is ~48,000 triangles, each running a 3D noise in
the vertex shader every frame. At detail 11 it is ~2,900 and **visually
identical** — the displacement is low-frequency, so the extra vertices resolve
nothing. Check what the detail parameter actually costs before raising it.

### 4. Allocating a tween per scroll event

```js
// creates a tween on every scroll update, then asks the engine to overwrite it
onUpdate: (self) => gsap.to(loop, { timeScale: 1 + v, duration: 0.4, overwrite: true })

// set it directly and smooth it yourself
onUpdate: (self) => { ts += (target - ts) * 0.15; loop.timeScale(ts); }
```

Anything in a scroll handler runs on the hottest path on the page. Allocation
there is pure churn.

### Cap the decorative layers at 30fps

Ambient motion — a shader ground, a slowly deforming object — does not need 60.
Halving the render calls gives the budget back to scrolling, which the visitor
genuinely can perceive. Skip on elapsed time inside the rAF loop rather than
using `setTimeout`.

### Measure, do not guess

Profile by removing one layer at a time in the live page and re-running the
same scripted scroll. Three candidates were wrong on this page: `will-change`
(no measurable effect), the custom cursor's blend mode (no measurable effect),
and the shader grounds themselves, which were nearly free once the count was
right. The two that mattered were not the two that looked expensive.

## Mobile specifics

- `100vh` is a lie on mobile browsers. Use `100dvh`, or `svh`/`lvh` deliberately.
- Address-bar resize re-fires `resize` and shifts every ScrollTrigger. Lenis or
  `ScrollTrigger.normalizeScroll(true)` handles it; do not enable both.
- `touch-action: pan-y` on horizontal drag surfaces so vertical scroll survives.
- Test on a mid-range Android, not a flagship. Throttle CPU 4x in DevTools as a
  proxy.
