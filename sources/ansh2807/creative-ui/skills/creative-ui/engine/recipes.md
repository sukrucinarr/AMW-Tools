# Recipes

Named moves, copy-paste ready. Check here before writing an effect from scratch.
Every one assumes the token floor from [taste.md](taste.md) and a reduced-motion
branch from [perf.md](perf.md).

---

## 1. Line reveal (the workhorse)

The highest quality-to-effort ratio move there is. Lines rise out of a mask.

```js
await document.fonts.ready;
const split = SplitText.create(".display", { type: "lines", mask: "lines", autoSplit: true });
gsap.from(split.lines, {
  yPercent: 110, duration: 0.9, stagger: 0.08, ease: "expo.out",
  scrollTrigger: { trigger: ".display", start: "top 80%", once: true },
});
```

Older GSAP: `new SplitText(el, { type: "lines", linesClass: "line" })`, wrap
each line in an `overflow: hidden` parent yourself, and `split.revert()` before
re-splitting on resize.

## 2. Staggered card grid

```js
gsap.set(".card", { autoAlpha: 0, y: 28 });
ScrollTrigger.batch(".card", {
  start: "top 85%", once: true,
  onEnter: (b) => gsap.to(b, { autoAlpha: 1, y: 0, duration: 0.55, stagger: 0.07, ease: "power3.out" }),
});
```

28px, not 60. 70ms, not 150. Those two numbers are the difference between
"designed" and "template".

## 3. Horizontal rail

```js
const track = document.querySelector(".rail__track");
const panels = gsap.utils.toArray(".rail__panel");

gsap.to(track, {
  x: () => -(track.scrollWidth - innerWidth),
  ease: "none",
  scrollTrigger: {
    trigger: ".rail", pin: true, scrub: 1, invalidateOnRefresh: true,
    end: () => "+=" + (track.scrollWidth - innerWidth),
    snap: { snapTo: 1 / (panels.length - 1), duration: 0.3, ease: "power1.inOut" },
  },
});
```

`x` and `end` as functions so a resize re-measures instead of breaking.

## 4. Pinned stage, three beats

```js
const tl = gsap.timeline({
  scrollTrigger: { trigger: ".stage", start: "top top", end: "+=300%", scrub: 0.6, pin: true },
});
tl.from(".beat-1", { autoAlpha: 0, y: 20 })
  .to(".beat-1", { autoAlpha: 0, y: -20 }, "+=0.5")
  .from(".beat-2", { autoAlpha: 0, y: 20 }, "<")
  .to(".beat-2", { autoAlpha: 0, y: -20 }, "+=0.5")
  .from(".beat-3", { autoAlpha: 0, y: 20 }, "<");
```

## 5. Ground shift

```html
<section data-ground="#0f1e17" data-ink="#f4f1ea">...</section>
```

```js
document.querySelectorAll("[data-ground]").forEach((sec) => {
  ScrollTrigger.create({
    trigger: sec, start: "top 60%", end: "bottom 60%",
    onToggle: ({ isActive }) => {
      if (!isActive) return;
      gsap.to(document.body, {
        backgroundColor: sec.dataset.ground, color: sec.dataset.ink,
        duration: 0.7, ease: "power2.inOut", overwrite: "auto",
      });
    },
  });
});
```

Move the ink with the ground or the text drops below contrast mid-transition.

## 6. Mask wipe

```js
gsap.from(".panel", {
  clipPath: "inset(0 0 100% 0)", duration: 0.9, ease: "expo.out",
  scrollTrigger: { trigger: ".panel", start: "top 78%", once: true },
});
```

Set the end state in CSS (`clip-path: inset(0 0 0 0)`) so it is correct with JS
off.

## 7. Magnetic button

```js
document.querySelectorAll("[data-magnetic]").forEach((el) => {
  const xTo = gsap.quickTo(el, "x", { duration: 0.5, ease: "power3" });
  const yTo = gsap.quickTo(el, "y", { duration: 0.5, ease: "power3" });
  const strength = 0.35;

  el.addEventListener("pointermove", (e) => {
    const r = el.getBoundingClientRect();
    xTo((e.clientX - (r.left + r.width / 2)) * strength);
    yTo((e.clientY - (r.top + r.height / 2)) * strength);
  });
  el.addEventListener("pointerleave", () => { xTo(0); yTo(0); });
});
```

Skip entirely on coarse pointers: `if (matchMedia("(pointer: coarse)").matches) return;`

## 8. Scroll progress bar

```js
gsap.to(".progress", {
  scaleX: 1, ease: "none", transformOrigin: "left center",
  scrollTrigger: { trigger: document.body, start: "top top", end: "bottom bottom", scrub: true },
});
```

`scaleX`, never `width`.

## 9. Header that hides going down, returns going up

```js
let last = 0;
lenis.on("scroll", ({ scroll }) => {
  const down = scroll > last && scroll > 120;
  gsap.to(".header", { yPercent: down ? -100 : 0, duration: 0.4, ease: "power3.out", overwrite: true });
  last = scroll;
});
```

Without Lenis, the same logic in a `scroll` listener guarded by
`requestAnimationFrame`.

## 10. Counter that only counts once

```js
const n = { v: 0 };
ScrollTrigger.create({
  trigger: ".stat", start: "top 85%", once: true,
  onEnter: () => gsap.to(n, {
    v: 128, duration: 1.4, ease: "power2.out", snap: { v: 1 },
    onUpdate: () => (el.textContent = n.v.toLocaleString()),
  }),
});
```

Use `font-variant-numeric: tabular-nums` or the layout jitters on every tick.

## 11. Parallax layers

```js
gsap.utils.toArray("[data-speed]").forEach((el) => {
  gsap.to(el, {
    yPercent: () => -20 * parseFloat(el.dataset.speed), ease: "none",
    scrollTrigger: { trigger: el.parentElement, start: "top bottom", end: "bottom top", scrub: true, invalidateOnRefresh: true },
  });
});
```

Keep total travel under ~25% of the element height. More than that and the
image separates from its container edges.

## 12. Marquee that respects the frame budget

```js
const loop = gsap.to(".marquee__track", {
  xPercent: -50, repeat: -1, duration: 22, ease: "none",
});
ScrollTrigger.create({
  trigger: ".marquee",
  onToggle: ({ isActive }) => (isActive ? loop.play() : loop.pause()),
});
```

Duplicate the track content once in markup so `-50%` loops seamlessly. Pause off
screen — always.

## 13. Sticky card stack

```css
.stack__card { position: sticky; top: 12vh; }
```

```js
gsap.utils.toArray(".stack__card").forEach((card, i, arr) => {
  gsap.to(card, {
    scale: 1 - (arr.length - i) * 0.02, ease: "none",
    scrollTrigger: { trigger: card, start: "top 12vh", end: "bottom top", scrub: true },
  });
});
```

## 14. Image sequence scrub (canvas)

```js
const frames = 120, images = [];
for (let i = 0; i < frames; i++) { const im = new Image(); im.src = `/seq/${String(i).padStart(4,"0")}.webp`; images.push(im); }
const ctx = canvas.getContext("2d");
const state = { f: 0 };

gsap.to(state, {
  f: frames - 1, ease: "none", snap: "f",
  scrollTrigger: { trigger: ".seq", start: "top top", end: "+=250%", scrub: true, pin: true },
  onUpdate: () => { const im = images[Math.round(state.f)]; im?.complete && ctx.drawImage(im, 0, 0, canvas.width, canvas.height); },
});
```

Sharper and more reliable than scrubbing a `<video>`, at the cost of payload.
Keep frames under 150 and each under 40kb.

## 15. Page transition (Motion, React)

```jsx
<AnimatePresence mode="wait" initial={false}>
  <motion.main key={pathname}
    initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }}
    transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}>
    {children}
  </motion.main>
</AnimatePresence>
```

Scroll to top on the exit callback, or the new page starts mid-scroll.

## 16. Thumbnail to detail

React: same `layoutId` on both elements ([state.md](state.md)).
Vanilla: GSAP Flip —

```js
const s = Flip.getState(".thumb");
container.appendChild(thumb);           // mutate the DOM
Flip.from(s, { duration: 0.6, ease: "power2.inOut", absolute: true, scale: true });
```

## 17. Velocity skew

```js
lenis.on("scroll", ({ velocity }) => {
  gsap.to(".skewable", { skewY: gsap.utils.clamp(-6, 6, velocity * 0.3), duration: 0.4, ease: "power3.out", overwrite: true });
});
```

Clamp hard. One element, one page.

## 18. Cursor with hover states

```js
const dot = document.querySelector(".cursor");
const xTo = gsap.quickTo(dot, "x", { duration: 0.35, ease: "power3" });
const yTo = gsap.quickTo(dot, "y", { duration: 0.35, ease: "power3" });
addEventListener("pointermove", (e) => { xTo(e.clientX); yTo(e.clientY); });

document.querySelectorAll("a, button").forEach((el) => {
  el.addEventListener("pointerenter", () => gsap.to(dot, { scale: 3, duration: 0.25 }));
  el.addEventListener("pointerleave", () => gsap.to(dot, { scale: 1, duration: 0.25 }));
});
```

Never hide the native cursor without a custom one that is at least as legible.
Skip on touch.
