# anime.js — the lighter alternative to GSAP

<https://animejs.com>, by Julian Garnier. MIT. v4 is a rewrite of the v3 API —
`anime({...})` is gone; the surface is now a set of named functions:
`animate()`, `createTimeline()`, `createScope()`, `stagger()`,
`createDraggable()`, `onScroll()`, `createDrawable()`, `createMotionPath()`,
`morphTo()`. **24.5KB total, and importable a la carte** — pull in only the
pieces a page actually uses.

```bash
npm i animejs
```

```js
import { animate, createTimeline, stagger } from "animejs";
```

## When this, not GSAP

This skill defaults to GSAP for scroll-linked work — see
[timeline.md](timeline.md) — and that default is correct for most of what this
skill builds: GSAP's plugin set (SplitText, Flip, Draggable, ScrollTrigger) is
free, mature, and already the pinned choice everywhere in this repo. Do not
add anime.js to a project that already has GSAP loaded; two general-purpose
animation engines on one page is exactly the redundancy
[compose.md](compose.md)'s two-library budget exists to prevent, and it costs
real bytes and a real second engine's worth of ticker overhead for zero gain.

Reach for anime.js instead when GSAP's weight isn't justified:

- **A standalone widget, embed, or micro-site** shipping outside this skill's
  normal build — a single animated banner, an embeddable badge, a component
  library's own demo page — where 24.5KB beats GSAP core plus whichever
  plugins the job needs.
- **A project that explicitly does not want a scroll library at all** and just
  needs clean keyframe timelines, staggers, and SVG line-drawing without
  ScrollTrigger's pinning/scrubbing machinery.
- **The user names it directly.** "Use anime.js for this" is a straight
  instruction; follow it rather than substituting GSAP because that's the
  default.

Never both. If a project already has anime.js from a prior build and now
needs scroll-linked pinning, either extend anime.js's own scroll module
(below) or replace it with GSAP — do not layer GSAP in beside it.

## Core API

```js
import { animate, stagger } from "animejs";

animate(".card", {
  translateY: [24, 0],
  opacity: [0, 1],
  duration: 600,
  delay: stagger(70),
  ease: "outExpo",
});
```

`animate()` accepts a selector, element, NodeList, or array. Property values
as `[from, to]` arrays are explicit two-point tweens; a single value animates
from the current computed style. `ease` takes named easings (`"outExpo"`,
`"inOutQuad"`, `"linear"`) or a custom bezier/spring string.

### Timelines

```js
import { createTimeline } from "animejs";

const tl = createTimeline({ defaults: { duration: 500, ease: "outQuad" } });

tl.add(".hero h1", { opacity: [0, 1], translateY: [16, 0] })
  .add(".hero p",  { opacity: [0, 1] }, "-=250")   // overlap, ms not seconds
  .add(".hero .cta", { scale: [0.9, 1] }, "<");     // start with previous
```

Position syntax mirrors GSAP's relative offsets, but in **milliseconds**, not
seconds — the most common porting mistake between the two.

### Stagger

```js
animate(".grid-item", {
  opacity: [0, 1],
  delay: stagger(60, { from: "center", grid: [8, 5], axis: "y" }),
});
```

### Scroll-linked (its own module, not a GSAP substitute for pinning)

```js
import { animate, onScroll } from "animejs";

animate(".reveal", {
  opacity: [0, 1],
  translateY: [30, 0],
  autoplay: onScroll({
    target: ".reveal",
    enter: "bottom-=10% top",
    leave: "top+=10% bottom",
    sync: 0.6,          // smoothing, not a raw toggle
  }),
});
```

`onScroll()` gives entrance/exit-triggered and scrubbed animation. It does
**not** give ScrollTrigger's `pin: true` — anime.js has no pinning primitive.
A page that needs a pinned, advance-by-scroll section needs GSAP; do not
attempt to fake pinning with `position: sticky` plus a scrubbed anime.js
tween unless the section is simple enough that sticky's native behavior is
sufficient on its own.

### Draggable

```js
import { createDraggable } from "animejs";

createDraggable(".chip", {
  container: ".hero",
  releaseEase: "outElastic",
  onGrab: () => {},
});
```

Comparable territory to GSAP's own Draggable + InertiaPlugin — see
[timeline.md](timeline.md) for that pairing, which is what the reference build
already uses since it's a GSAP-owned page.

### SVG

```js
import { createDrawable, createMotionPath, morphTo } from "animejs";

createDrawable("path.diagram", { duration: 1400, ease: "inOutQuad" });
createMotionPath("path.route").add(".marker", { duration: 3000 });
morphTo("path.shape-a", "path.shape-b", { duration: 800 });
```

Direct equivalents to GSAP's DrawSVGPlugin, MotionPathPlugin, and
MorphSVGPlugin — pick whichever engine already owns the page.

## Composition rule

If a build genuinely needs anime.js (standalone widget, explicit request),
[compose.md](compose.md)'s single-owner table applies to it exactly as it does
to GSAP: one animation engine per page, full stop. `createScope()` exists for
the same reason GSAP's `gsap.context()` does — scope selectors and reverts to
a container, which matters in any component-driven framework (React, Vue) so
teardown doesn't leak triggers across re-renders.

Docs: <https://animejs.com/documentation/> · Repo:
<https://github.com/juliangarnier/anime>
