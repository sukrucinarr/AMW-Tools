# Verification

A build is not finished when it renders. It is finished when you have looked at
it at several scroll positions, at three widths, with motion reduced, and with
the console open — and can say what you saw.

**Never report "should work".** Report what the frames and the console said.

## The pass

### 1. Static scan

```bash
node scripts/doctor.mjs ./path/to/project
```

Catches the mechanical failures without a browser: unregistered plugins, a
missing RAF loop, two smooth-scroll owners, layout properties in scroll-linked
tweens, no reduced-motion branch, missing cleanup, unclamped device pixel ratio,
missing refresh after image load. Fix every `error` before opening a browser;
`warn` items are judgement calls.

### 2. Scroll strip

```bash
node scripts/shoot.mjs http://localhost:3000 --shots 8 --out ./shots
```

Eight frames evenly spaced through the document, plus every console message and
failed request, written to `shots/report.json`.

Read the strip as a sequence, not as eight separate screenshots. What you are
looking for:

- **A frame where nothing has arrived.** Copy still at `opacity: 0` past its
  trigger point means the trigger never fired or fired against the wrong
  scroller.
- **Two adjacent frames that look identical.** Dead scroll. Either the section
  is too long or its device does nothing. Check it against the scroll score —
  authored stillness is fine, unplanned stillness is a bug.
- **Two adjacent frames that look the same as each other but from different
  sections.** The variety law has been broken.
- **Copy that lands after the moment it describes.** The pinned-section cue
  timing bug from [devices.md](devices.md). Invisible in any single frame.
- **A pin that jumps.** Compare the frame before and after the pin boundary.
- **Text over an image with no scrim** at the exact frame where the image is
  brightest.

### 3. Widths

Re-shoot at 390, 768 and 1440. `--width 390`.

- No horizontal scroll at 320px.
- The H1 is still 2-3 lines at every width.
- Horizontal rails have collapsed to something a thumb can use.
- Pointer-only devices have a touch answer.

### 4. Reduced motion

```bash
node scripts/shoot.mjs http://localhost:3000 --reduced --shots 6
```

Every frame must be a complete, readable page. If any frame is blank, or copy
is missing, or a pinned section has collapsed to nothing, the reduced-motion
branch is wrong — that is a functional bug, not a styling nicety.

### 5. JS off

Load the page with JavaScript disabled. Content present, readable, navigable.
An `opacity: 0` element awaiting a trigger that will never fire is the failure
this catches.

### 6. Console

Zero errors after a full scroll. Common ones and what they mean:

| Message | Meaning |
|---|---|
| `Invalid property ... plugin missing?` | Plugin not registered |
| `Cannot read properties of null` in a trigger | Element queried before it existed |
| `ScrollTrigger target not found` | Selector typo, or the element is inside a component that had not mounted |
| WebGL context lost | Too many contexts, or a scene never disposed |
| 404 on a font/image | Fixes CLS and LCP at the same time |

## When you need to poke at the page, not photograph it

`shoot.mjs` answers "does the whole scroll hold up". It does not help when you
need to click something, watch one value change, or work out *why* a trigger
did not fire. For that, drive the page interactively.

The cheapest route is the Playwright Agent CLI, which keeps a browser process
alive between commands so there is no per-command startup cost, and returns a
compact snapshot with element refs rather than a screenshot you have to read:

```bash
npm install -g @playwright/cli
```

Commands worth knowing: `open`, `click`, `type`, `fill`, `press`, `screenshot`,
`console`, `network`, `run-code`, `tab-list` / `tab-new` / `tab-select`,
`state-save`, `tracing-start`, `close-all`.

`run-code` is the one that matters for motion debugging — it evaluates in page
context, so you can ask the page directly instead of inferring from pixels:

```js
ScrollTrigger.getAll().map(t => ({ trigger: t.trigger?.className, start: t.start, end: t.end, active: t.isActive }))
```

```js
getComputedStyle(el).transform          // did it actually land?
el.getAttribute("style")                // what did the library write inline?
gsap.getTweensOf(el).map(t => t.progress())
```

Three real bugs in this repo's own starter were found this way and would not
have been visible in a screenshot: a transform that ended 93px short because a
CSS percentage rest state was parsed as pixels, a background colour crawling
seconds behind the scroll because CSS and JS were both animating it, and white
cards inheriting cream text from a colour-shifting section. **When a frame looks
wrong, ask the DOM before changing the code.**

## Reporting

Give the user the outcome, not the machinery. Good:

> Built and checked: 8-frame scroll pass at 1440 and 390, plus a reduced-motion
> pass. Console clean. Two fixes along the way — the pricing section's headline
> was arriving a beat late behind its pin, and the testimonial images had no
> dimensions, which was shifting the layout on load.

Bad:

> I used ScrollTrigger with pin: true and Lenis with lerp 0.1, then ran
> Playwright.

If something is still wrong and you could not fix it, say so plainly with what
you saw. A known, stated defect is worth more than a clean-sounding summary.
