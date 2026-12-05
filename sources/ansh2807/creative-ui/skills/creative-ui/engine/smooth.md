# Lenis

Smooth scroll by Darkroom Engineering (<https://lenis.dev>). It intercepts wheel
and touch input and interpolates `scrollTop` toward a target, so travel gets
weight instead of snapping a notch at a time.

It is the default smooth-scroll owner for new work: ~3kb, no wrapper element, no
`position: fixed` transform hacks, keeps native scrollbar and anchor behaviour,
and syncs cleanly with ScrollTrigger.

```bash
npm i lenis
```

## Minimum viable

```js
import Lenis from "lenis";
import "lenis/dist/lenis.css";   // one line: html.lenis { height: auto } etc.

const lenis = new Lenis({
  lerp: 0.1,               // 0.05 heavy, 0.1 default, 0.2 snappy
  wheelMultiplier: 1,
  touchMultiplier: 1.5,
  smoothWheel: true,
  syncTouch: false,        // leave false: native touch scroll feels better
});

function raf(time) {
  lenis.raf(time);
  requestAnimationFrame(raf);
}
requestAnimationFrame(raf);
```

`duration` (seconds) and `lerp` (per-frame interpolation) are mutually
exclusive. Use `lerp` — it is frame-rate independent in current versions and
easier to reason about.

## GSAP sync

**Not optional when both are present.** Two independent RAF loops means
ScrollTrigger reads a scroll position Lenis has already moved past, and you get
one-frame judder on every scrubbed animation.

```js
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";

gsap.registerPlugin(ScrollTrigger);

const lenis = new Lenis();

// 1. Lenis tells ScrollTrigger every time it moves.
lenis.on("scroll", ScrollTrigger.update);

// 2. GSAP's ticker drives Lenis — one loop, one clock.
gsap.ticker.add((time) => {
  lenis.raf(time * 1000);      // GSAP ticker is seconds, Lenis wants ms
});

// 3. Kill GSAP's lag smoothing, which would otherwise skip Lenis frames.
gsap.ticker.lagSmoothing(0);
```

Do this once, at app init, before any ScrollTrigger is created.

## Anchors and programmatic scroll

```js
lenis.scrollTo("#pricing", { offset: -80, duration: 1.2 });
lenis.scrollTo(0, { immediate: true });

lenis.stop();    // e.g. while a modal or mobile nav is open
lenis.start();
```

Always `lenis.stop()` when a scroll-locking overlay opens. Setting
`overflow: hidden` on `body` does not stop Lenis, because Lenis is not using
native scroll for the wheel.

## Reading progress

```js
lenis.on("scroll", ({ scroll, limit, velocity, direction, progress }) => {
  document.documentElement.style.setProperty("--progress", progress);
  header.classList.toggle("is-up", direction === -1);
});
```

`velocity` is the cheapest source of "skew on fast scroll" — clamp it hard
(`gsap.utils.clamp(-20, 20, velocity)`) or it looks like a glitch.

## React

```bash
npm i lenis
```

```jsx
"use client";
import { ReactLenis } from "lenis/react";

export default function SmoothScroll({ children }) {
  return (
    <ReactLenis root options={{ lerp: 0.1 }}>
      {children}
    </ReactLenis>
  );
}
```

Wrap the app once in the root layout. Access the instance with
`useLenis((lenis) => { ... })`. With `root`, Lenis owns `window` scroll — do not
also wrap a scroll container.

For the GSAP sync in React, do it inside the provider with `useEffect` +
`useLenis`, and remove the ticker callback on unmount:

```jsx
const lenis = useLenis();
useEffect(() => {
  if (!lenis) return;
  const update = (time) => lenis.raf(time * 1000);
  lenis.on("scroll", ScrollTrigger.update);
  gsap.ticker.add(update);
  gsap.ticker.lagSmoothing(0);
  return () => { gsap.ticker.remove(update); lenis.off("scroll", ScrollTrigger.update); };
}, [lenis]);
```

## Reduced motion

Do not initialise Lenis at all. Smooth scroll is exactly the class of motion the
setting exists for, and vestibular users report it as the worst offender.

```js
const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const lenis = reduce ? null : new Lenis();
```

Everything downstream must tolerate `lenis === null`.

## Things that break

| Symptom | Fix |
|---|---|
| `position: fixed` element drifts | It is inside a transformed ancestor. Move it to a direct child of `body` |
| `position: sticky` never sticks | An ancestor has `overflow: hidden` — unrelated to Lenis, but Lenis is usually blamed |
| Modal scrolls the page behind it | `lenis.stop()` on open, `lenis.start()` on close |
| Inner scrollable panel does not scroll | Add `data-lenis-prevent` to that element |
| Anchor links jump instantly | Use `lenis.scrollTo()`, not `element.scrollIntoView()` |
| Scroll length is wrong after images load | `ScrollTrigger.refresh()` — Lenis reads document height too |
| Judder on scrubbed animations | The GSAP sync block above is missing or partial |
| Nothing smooth on mobile | Expected. `syncTouch: true` enables it but degrades native feel; test before enabling |

## Escape hatches

- `data-lenis-prevent` on a nested scroll container.
- `data-lenis-prevent-wheel` / `data-lenis-prevent-touch` for one input only.
- `lenis.options.wheelMultiplier = 0` to freeze wheel while keeping keyboard.

Docs: <https://lenis.dev> · <https://github.com/darkroomengineering/lenis>
