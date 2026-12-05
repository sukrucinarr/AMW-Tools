# The scroll device kit

Adapted from [nateherkai/scroll-craft](https://github.com/nateherkai/scroll-craft).
Its central insight is the one worth keeping: **variety is the product.** Five
sections that behave identically are one section shown five times, and the
visitor stops scrolling as soon as they work that out.

## The variety law

- A page uses **at least four device families**.
- **Never the same device twice in a row.**
- **At most two scrub devices per page** — they are the heaviest thing you can
  ship and the third one is no longer a surprise.
- One device is the **signature move**. The rest support it.

Write the scroll score before any markup: one line per section, naming its
device and its purpose. If two adjacent lines match, change one.

```
01 hero        kinetic type      the promise, assembled line by line
02 problem     ground shift      colour drains as the copy gets colder
03 product     pin + advance     three claims, one stage
04 proof       horizontal rail   six logos, side travel, no marquee
05 how         mask reveal       diagram draws itself
06 price       static            the page finally stops moving   <- deliberate silence
07 cta         pointer-driven    the button follows you
```

That "deliberate silence" line matters. A page that never stops moving has no
emphasis. Authored stillness before the CTA is the cheapest way to make the CTA
land — and record it in the score so the verification pass can tell it apart
from dead scroll.

---

## The families

### 1. Scrub — the wheel is a scrubber
Pre-rendered motion (video, image sequence, canvas) plays one frame per notch.
The most screenshot-worthy device, so spend it on the open.
`scrub: true`, `ease: "none"`, `pin: true`. Video must be `muted playsinline`,
seeked not played, with a poster held until a real frame paints — iOS keeps a
seeked-but-never-played muted video blank. Encode at a high keyframe density
(`-g 4`) or seeking stutters. Budget: 1-2 per page.

### 2. Pin + advance — one stage, several beats
The section pins and its contents swap. Cheap, robust, works everywhere, and it
is the correct default when a section has three things to say and one image to
say them against.
```js
const tl = gsap.timeline({ scrollTrigger: {
  trigger: ".stage", start: "top top", end: "+=300%", scrub: 0.6, pin: true }});
tl.to(".beat-1", { autoAlpha: 0 }).from(".beat-2", { autoAlpha: 0 }, "<");
```

### 3. Horizontal rail — travel sideways
Vertical scroll becomes lateral movement. Meaningful for sequences, timelines,
and collections. Meaningless for three feature cards.
```js
gsap.to(".rail__track", { xPercent: -100 * (panels - 1), ease: "none",
  scrollTrigger: { trigger: ".rail", pin: true, scrub: 1,
    snap: 1 / (panels - 1), end: () => "+=" + track.offsetWidth }});
```
`end` must be a function so it re-measures on refresh. On mobile, collapse to a
vertical stack or a native swipe carousel — never keep a 4-panel rail at 390px.

### 4. Kinetic type — the words are the animation
Lines, words, or characters assemble. GSAP SplitText with a `mask` on lines is
the highest quality-to-effort ratio in this entire kit.
```js
const split = SplitText.create(".display", { type: "lines", mask: "lines" });
gsap.from(split.lines, { yPercent: 110, stagger: 0.08, duration: 0.8, ease: "expo.out" });
```
Split after `document.fonts.ready`, and `revert()` before re-splitting on
resize. Characters, not lines, only for short display strings — char-splitting a
paragraph destroys it for screen readers and for reading.

### 5. Ground shift — the page changes colour as you travel
The cheapest device with the largest perceived effect. Each section declares a
ground colour; the body interpolates between them.
```js
document.querySelectorAll("[data-ground]").forEach((sec) => {
  ScrollTrigger.create({ trigger: sec, start: "top 60%", end: "bottom 60%",
    onToggle: ({ isActive }) => isActive &&
      gsap.to(document.body, { backgroundColor: sec.dataset.ground, duration: 0.6 }) });
});
```
Ink colour must move with it, or the text drops below contrast mid-transition.

### 6. Mask reveal — content is uncovered, not faded
`clip-path` animation. Composited, cheap, and it reads as craft where a fade
reads as default.
```js
gsap.from(".panel", { clipPath: "inset(0 0 100% 0)", duration: 0.9, ease: "expo.out",
  scrollTrigger: { trigger: ".panel", start: "top 75%" }});
```
Also: `DrawSVGPlugin` for a diagram that draws itself, which is the right answer
for "how it works" sections almost every time.

### 7. Sticky stack — cards deal onto a pile
Each card sticks, the next slides over it, earlier ones scale back slightly.
Overused in 2023-24, so it needs a reason: it earns its place when the cards are
genuinely sequential (steps, chapters, a timeline).
```css
.card { position: sticky; top: 12vh; }
```
plus a small `scale`/`opacity` scrub per card. Pure CSS sticky handles most of
it; GSAP only adds the depth cue.

### 8. Pointer-driven — the thing that moves is not scrolling
Magnetic buttons, tilt, a trailing cursor, parallax on pointer. Breaks the
one-input monotony of a scroll page. Use `gsap.quickTo` (see
[timeline.md](timeline.md)), never a tween per `pointermove`.
**Every pointer device needs a touch answer** — on a phone there is no pointer,
so the section must still read.

### 9. Velocity response — the page reacts to how fast you scroll
Skew, blur, or stretch proportional to scroll velocity. One clamped, subtle use
per page; unclamped it looks like a rendering bug.
```js
lenis.on("scroll", ({ velocity }) =>
  gsap.to(".skewable", { skewY: gsap.utils.clamp(-6, 6, velocity * 0.3), duration: 0.4 }));
```

### 10. Static — the page holds still
A full section with no scroll-linked motion at all. This is a device. Use it
before the price, before the CTA, or anywhere the visitor needs to actually
read something.

---

## Cue timing: the bug that hides from screenshots

In a pinned section, the stage is on screen for roughly **one viewport before
its pinned travel begins**. If you time copy against the pinned timeline's
progress alone, every cue fires late by that amount — and a single screenshot at
any given scroll position looks fine. It only shows up as "the text arrives
after the moment it describes."

Fix: time cues against the **pinned trigger's own progress**, and verify with a
strip of frames across the whole section (`scripts/shoot.mjs`), not with one
screenshot.

## Mobile

Every device needs a phone answer decided at score time, not discovered later:

| Device | Phone |
|---|---|
| Scrub | Shorter clip, lower bitrate, or a poster + 3 stills |
| Pin + advance | Keep — works well, shorten the travel |
| Horizontal rail | Vertical stack or native swipe |
| Kinetic type | Keep, reduce travel |
| Ground shift | Keep — free |
| Mask reveal | Keep |
| Sticky stack | Keep, reduce the scale delta |
| Pointer-driven | Replace with an entrance or a press state |
| Velocity | Drop |

Use `gsap.matchMedia()` so the desktop version reverts cleanly rather than
running invisibly.
