# GSAP + ScrollTrigger

The scroll-timeline engine. Use it whenever scroll position, not component
state, is what drives the animation.

Since Webflow's acquisition of GreenSock, **the whole plugin set is free**,
including what used to be Club-only: SplitText, MorphSVG, DrawSVG, ScrollSmoother,
Inertia, GSDevTools, CustomBounce, CustomWiggle. There is no paywall to route
around any more, so stop shipping hand-rolled substitutes for SplitText.

```bash
npm i gsap
```

```js
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { SplitText } from "gsap/SplitText";

gsap.registerPlugin(ScrollTrigger, SplitText);
```

**Register every plugin before use.** A silently unregistered plugin is the #1
"my animation does nothing" cause; the tween runs, the plugin property is
ignored. `scripts/doctor.mjs` scans for this.

## Core

```js
gsap.to(el, { x: 200, duration: 0.6, ease: "power3.out" });
gsap.from(el, { autoAlpha: 0, y: 24 });          // animates *to* current state
gsap.fromTo(el, { scale: 0.9 }, { scale: 1 });   // explicit both ends
gsap.set(el, { willChange: "transform" });        // instant, no tween
```

Use `autoAlpha` rather than `opacity` when the element should also stop
receiving pointer events — it drives `visibility` alongside opacity.

### Timelines

A timeline is the unit you should be reaching for; a page of independent tweens
is impossible to retime.

```js
const tl = gsap.timeline({
  defaults: { duration: 0.6, ease: "power3.out" },
  paused: true,
});

tl.from(".hero__line", { yPercent: 110, stagger: 0.08 })
  .from(".hero__sub",  { autoAlpha: 0 }, "-=0.35")   // relative offset
  .from(".hero__cta",  { autoAlpha: 0, y: 12 }, "<") // with previous start
  .to(".hero__rule",   { scaleX: 1 }, "cta");        // named label
```

Position parameter, in order of usefulness: `"<"` (start with previous),
`"-=0.35"` (overlap), `"+=0.2"` (gap), `1.4` (absolute seconds), `"label"`.
Overlap is what makes a sequence feel authored instead of queued.

### Stagger

```js
stagger: 0.06                                    // simple
stagger: { each: 0.06, from: "center", ease: "power2.inOut" }
stagger: { amount: 0.5, grid: [4, 6], from: "edges", axis: "y" }
```

`amount` spreads a fixed total across however many elements exist — safer than
`each` for lists whose length you do not control.

### Eases

| Ease | Use for |
|---|---|
| `power2.out` / `power3.out` | the default for anything entering. Fast start, soft landing |
| `power2.inOut` | movement between two resting states |
| `expo.out` | large travel that must feel effortless — hero reveals, panel slides |
| `back.out(1.4)` | one playful accent, not a page-wide habit |
| `elastic.out(1, 0.4)` | almost never. It reads as a template |
| `none` (linear) | **anything scrubbed by scroll.** Easing a scrubbed tween fights the user's hand |
| `steps(24)` | frame-stepping, sprite sheets, counters |

Custom curve when the brand needs its own feel:

```js
import { CustomEase } from "gsap/CustomEase";
gsap.registerPlugin(CustomEase);
CustomEase.create("brand", "M0,0 C0.16,1 0.3,1 1,1");
gsap.to(el, { y: 0, ease: "brand" });
```

## ScrollTrigger

```js
gsap.to(".panel", {
  xPercent: -300,
  ease: "none",
  scrollTrigger: {
    trigger: ".rail",
    start: "top top",       // trigger-point  scroller-point
    end: "+=3000",          // or "bottom top", or a function
    scrub: 1,               // seconds of catch-up; `true` = 1:1, no smoothing
    pin: true,
    anticipatePin: 1,       // reduces the pin flicker on fast scroll
    invalidateOnRefresh: true,
    // markers: true,       // dev only — never ship
  },
});
```

### The config that actually matters

- **`start` / `end`** are `"<trigger position> <scroller position>"`.
  `"top 80%"` = the top of the trigger hits 80% down the viewport.
  `"+=100%"` on `end` means "one viewport of travel after start".
- **`scrub`** turns the tween into a function of scroll. Use `scrub: 1` for
  weighted catch-up, `scrub: true` for direct 1:1 (needed for video scrubbing
  and canvas sequences). Always pair with `ease: "none"`.
- **`pin`** freezes the trigger element while its travel plays out.
  `pinSpacing: false` when the pinned element sits inside a container that
  already reserves the space. A pinned element must not be inside a parent with
  `overflow: hidden` or a CSS `transform`.
- **`toggleActions: "play none none reverse"`** — the four slots are
  onEnter, onLeave, onEnterBack, onLeaveBack. This is the non-scrubbed default
  worth knowing; `"play none none none"` for one-shot reveals that should stay.
- **`once: true`** for entrance reveals you never want replayed.
- **`snap: { snapTo: 1 / (panels - 1), duration: 0.3, ease: "power1.inOut" }`**
  for a rail that should land on panels.

### Batch reveals

For a grid or list, one `ScrollTrigger.batch` beats N triggers:

```js
ScrollTrigger.batch(".card", {
  start: "top 85%",
  once: true,
  onEnter: (batch) =>
    gsap.to(batch, { autoAlpha: 1, y: 0, stagger: 0.08, duration: 0.5 }),
});
gsap.set(".card", { autoAlpha: 0, y: 28 });
```

### Responsive: `gsap.matchMedia`

Never branch on a one-time `window.innerWidth` check. `matchMedia` re-runs and
auto-reverts on resize.

```js
const mm = gsap.matchMedia();

mm.add(
  {
    isDesktop: "(min-width: 900px)",
    isMobile: "(max-width: 899px)",
    reduced: "(prefers-reduced-motion: reduce)",
  },
  (ctx) => {
    const { isDesktop, reduced } = ctx.conditions;
    if (reduced) {
      gsap.set(".reveal", { autoAlpha: 1, y: 0 });
      return;
    }
    gsap.from(".reveal", {
      y: isDesktop ? 60 : 24,
      autoAlpha: 0,
      scrollTrigger: { trigger: ".reveal", start: "top 85%" },
    });
  }
);

// mm.revert() on teardown kills everything it created.
```

This is the sanctioned reduced-motion branch for GSAP work. See
[perf.md](perf.md).

### Refresh timing — the bug you will actually hit

ScrollTrigger measures the document once. Anything that changes height *after*
that measurement leaves every trigger off by that amount: images without
dimensions, webfonts, lazy content, an accordion.

```js
// images
window.addEventListener("load", () => ScrollTrigger.refresh());
// fonts
document.fonts.ready.then(() => ScrollTrigger.refresh());
// anything you toggle
ScrollTrigger.refresh();
```

Set `width`/`height` (or `aspect-ratio`) on every image so the reserve happens
before load and CLS stays at zero.

### Mobile

`ScrollTrigger.normalizeScroll(true)` moves scrolling onto the main thread and
fixes the address-bar resize jump that shifts every trigger on iOS. It costs
some native feel — test it, do not apply it reflexively. If Lenis is present,
Lenis already owns this; do not enable both.

## React

Use the official hook. It scopes selectors and reverts everything on unmount,
which removes the entire class of "animations pile up on re-render" bugs.

```bash
npm i gsap @gsap/react
```

```jsx
import { useRef } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";

gsap.registerPlugin(useGSAP, ScrollTrigger);

export function Section() {
  const root = useRef(null);

  useGSAP(
    () => {
      // ".line" is scoped to root — no global leakage
      gsap.from(".line", {
        yPercent: 100,
        stagger: 0.06,
        scrollTrigger: { trigger: root.current, start: "top 75%" },
      });
    },
    { scope: root }
  );

  return <section ref={root}>...</section>;
}
```

In Next.js App Router this component must be `"use client"`, and ScrollTrigger
must not be imported at module scope in a server component.

## Plugins worth knowing

- **SplitText** — line/word/char splitting for text reveals. Classic API:
  `const split = new SplitText(el, { type: "lines,words" })`, then animate
  `split.lines`, and call `split.revert()` before re-splitting on resize.
  GSAP 3.13+ adds `SplitText.create(el, { type: "lines", mask: "lines",
  autoSplit: true })`, which handles the resize re-split and the overflow mask
  for you — prefer it when available. Always split *after* `document.fonts.ready`.
- **Flip** — animate between two DOM states, including across layout changes and
  parent swaps. `const s = Flip.getState(els); /* mutate DOM */ Flip.from(s, {
  duration: 0.6, ease: "power2.inOut", absolute: true })`. This is the correct
  tool for a thumbnail expanding into a detail view.
- **Observer** — normalized wheel / touch / pointer events without wiring three
  listeners. The basis of section-snap and "scroll hijack" navigation.
- **ScrollSmoother** — GreenSock's own smooth scroll, built on ScrollTrigger.
  It is a direct alternative to Lenis, not a companion. **Pick one.** Lenis is
  lighter and framework-agnostic; ScrollSmoother integrates natively with
  ScrollTrigger and adds `data-speed` / `data-lag` parallax for free.
- **MotionPathPlugin** — move an element along an SVG path.
- **DrawSVGPlugin** — stroke drawing for line illustrations and diagrams.
- **MorphSVGPlugin** — shape-to-shape morphing.
- **InertiaPlugin** — flick / momentum, pairs with Draggable.

## Pointer-follow without a tween per frame

`quickTo` reuses one tween. This is the correct way to build a cursor, a
magnetic button, or a tilt.

```js
const xTo = gsap.quickTo(cursor, "x", { duration: 0.4, ease: "power3" });
const yTo = gsap.quickTo(cursor, "y", { duration: 0.4, ease: "power3" });
window.addEventListener("pointermove", (e) => { xTo(e.clientX); yTo(e.clientY); });
```

## Cleanup

```js
const ctx = gsap.context(() => { /* tweens + triggers */ }, scopeEl);
// later
ctx.revert();                              // reverts styles AND kills triggers
ScrollTrigger.getAll().forEach((t) => t.kill());
```

`useGSAP` does this for you. Vanilla SPAs and page transitions must do it
manually or triggers accumulate across navigations.

## Common failures

| Symptom | Cause |
|---|---|
| Nothing happens | Plugin not registered, or the trigger element does not exist yet |
| Element animates but never reaches its end position | Unit collision — see below |
| A colour or size tween crawls seconds behind the scroll | A CSS `transition` on the same property — see below |
| Triggers fire at the wrong scroll point | Height changed after measurement — call `ScrollTrigger.refresh()` |
| Pin jumps / flickers | Pinned element inside `overflow: hidden` or a transformed parent; add `anticipatePin: 1` |
| Scrub feels laggy or rubbery | You eased a scrubbed tween. Set `ease: "none"` |
| Animation replays every re-render | Not using `useGSAP` / `gsap.context` |
| Judder with smooth scroll | Lenis and ScrollTrigger are not sharing a ticker — see [smooth.md](smooth.md) |
| Works on desktop, drifts on iOS | Address-bar resize; `normalizeScroll` or let Lenis own scroll |

## Two conflicts that produce silent, confusing failures

Both of these have been hit in real builds from this repo. Neither throws, and
neither is visible in a single screenshot taken at the wrong moment.

### Unit collision: CSS percentage rest state + `yPercent`

Setting the rest state in CSS is correct — it keeps the page right with JS
disabled. But GSAP parses the computed transform into **pixels**, then applies
`yPercent` *on top* of that parsed `y`. Zeroing only `yPercent` leaves the
pixels behind and the element never arrives.

```css
.js .line > span { transform: translateY(110%); }   /* no-JS rest state */
```

```js
gsap.to(".line > span",     { yPercent: 0 });                      // BROKEN
// inline result: translate(0%, 0%) translate3d(0px, 93.34px, 0px)

gsap.fromTo(".line > span", { yPercent: 110, y: 0 },
                            { yPercent: 0,   y: 0 });              // correct
```

Rule: when a transform's rest state comes from CSS, declare **both** units in
`fromTo`. The same trap applies to `xPercent`/`x`.

### Two owners on one property

A CSS `transition` on a property GSAP is tweening means the browser animates
toward *every frame GSAP writes*. The result lags far behind the scroll and
looks like a performance problem.

```css
body { transition: background-color 900ms ease; }   /* remove this */
```

```js
gsap.to(document.body, { backgroundColor: "#0f1a17", duration: 0.7 });
```

Rule: one animator per property. If GSAP owns it, CSS does not transition it.
The reverse is also fine — pick one. `scripts/doctor.mjs` cannot see this one;
it shows up in the scroll strip as a colour that is still changing three frames
after the section ended.

Docs: <https://gsap.com/docs/v3/> · ScrollTrigger:
<https://gsap.com/docs/v3/Plugins/ScrollTrigger/>
