# Composition — mixing sources without clashes

The skill's whole value is that it can take a scroll mechanic from one place, a
component from another, an effect from a third, and a taste floor of its own,
and produce something that reads as **one** thing. That only works if the
composition is governed. Ungoverned, mixing sources produces the specific,
recognisable mess of a page assembled from tutorials: three animation libraries,
four fonts, two scroll owners, and z-index numbers in the thousands.

This file is the governor. Read it whenever more than one source is in play.

---

## 1. The single-owner rules

For each of these, **exactly one owner per project**. Not one per section, not
one per component — one, globally. Decide at scaffold time and enforce on every
import afterwards.

| Concern | One owner | What a second one does |
|---|---|---|
| Smooth scroll | Lenis **or** Locomotive **or** ScrollSmoother **or** native | Two things write `scrollTop`; judder that reads as a perf bug |
| Scroll-linked timeline | GSAP ScrollTrigger | Two systems measuring the document; triggers fire at different points |
| Component/state motion | Motion (`motion/react`) | `framer-motion` + `motion` both installed = two React contexts, doubled bundle |
| RAF clock | `gsap.ticker` | Two loops, one frame of lag on everything scrubbed |
| Design tokens | your `:root` block | A sourced component's palette leaking into the page |
| Type scale | your ramp | Four fonts and no hierarchy |
| Icon set | one (usually `lucide-react`) | Two visual weights in the same row |
| `cn()` / class merge util | one | Silent duplicate Tailwind classes that do not merge |
| Tailwind config | one, one major version | v3 and v4 syntax in the same tree; arbitrary values stop compiling |
| 3D renderer | one `<Canvas>` or one `WebGLRenderer` | Context limit hit; "WebGL context lost" |

When a sourced component brings its own owner for any row above, **strip the
owner and keep the component.** That is the single most common integration edit.

---

## 2. Animation-library consolidation

This is where clashes actually happen, because every registry assumes a
different one.

```
21st.dev      -> usually motion/react
React Bits    -> per component; some GSAP, some motion, some plain CSS/RAF
Skiper UI     -> framer-motion AND gsap
VengeanceUI   -> framer-motion
```

Resolve to **at most two** libraries in a project, split by job:

- **GSAP** — anything driven by scroll position, anything with a timeline, text
  splitting, SVG drawing.
- **Motion** — anything driven by React state: mount/unmount, layout, gestures.

Consolidation moves, in order of preference:

1. **`framer-motion` -> `motion/react`.** They are the same library; `motion` is
   the current package. Change the import path, keep the code. Never install
   both — that is two copies of the same runtime and two `MotionConfig`
   contexts.
2. **Component uses GSAP for a state transition** (hover, open/close) in a React
   tree that already uses Motion: rewrite it as a Motion variant. It is usually
   five lines shorter.
3. **Component uses Motion's `useScroll` for a pinned section**: rewrite on
   ScrollTrigger. Motion's scroll hooks cannot pin, snap, or refresh, and a
   half-pinned section is worse than either.
4. **Component ships its own RAF loop** (a marquee, a ticker, a canvas
   background): fold it into `gsap.ticker` if GSAP is present, so it pauses and
   resumes with everything else.

If after consolidation a single component is the only reason a third library is
in `package.json`, **rewrite the component or drop it.** One carousel is not
worth 40kb and a second scroll owner.

---

## 3. The normalisation pipeline

Every sourced component passes through this before it is committed. No
exceptions, including "it already looks fine."

1. **Ownership strip** — remove any smooth-scroll init, global RAF loop,
   `registerPlugin` call, `MotionConfig`, or Tailwind `@layer base` the
   component brought with it. Those belong to the app shell.
2. **Token swap** — every literal colour, radius, shadow, and font becomes a
   token. `bg-indigo-600` -> `bg-[var(--accent)]` or your Tailwind token.
3. **Timing swap** — every duration and easing re-mapped to the motion scale in
   [taste.md](taste.md). This is the step that makes a page feel like one page.
4. **Density fit** — its padding and gaps re-expressed on your space scale.
   Sourced components are usually tuned for a showcase page and are too tight
   or too airy for a real layout.
5. **A11y pass** — focus ring, keyboard operability, `aria-label` on icon-only
   controls, hover state has a focus twin, contrast re-checked after the palette
   swap.
6. **Reduced-motion branch** — most registry components animate
   unconditionally. Add the branch.
7. **Dead code strip** — unused variants, `cva` branches nothing selects, props
   nothing passes.
8. **Rename** — into your own naming, in your own folder. A component called
   `Skiper40` in a client codebase tells the next developer nothing and tells
   the client where you got it.

A component that has been through all eight is indistinguishable from one you
wrote, which is the point.

---

## 4. Structural conflicts and their fixes

These are the ones that produce "it works alone, breaks on the page."

| Symptom | Cause | Fix |
|---|---|---|
| `position: fixed` header drifts while scrolling | It is inside an ancestor with a CSS `transform` — often a sourced wrapper with `motion.div` animating `y`, or Locomotive v4's container | Move it to a direct child of `body` |
| `position: sticky` never sticks | An ancestor has `overflow: hidden` — very common on sourced section wrappers | Remove the overflow, or move the sticky element up a level |
| A pinned section jumps or flickers | Pinned element inside `overflow: hidden` or a transformed parent | Same fix, plus `anticipatePin: 1` |
| Nested scroll container does nothing | Smooth scroll swallows the wheel event | `data-lenis-prevent` on that element |
| Modal scrolls the page behind it | `overflow: hidden` on body does not stop a smooth-scroll library | `lenis.stop()` / `.start()` |
| Two canvas backgrounds, one goes black | WebGL context limit | One `<Canvas>`; render both effects into it, or make one CSS |
| z-index war between a sourced nav and a sourced modal | Each shipped its own arbitrary z-index | One z-scale in the token block: `--z-base/sticky/header/overlay/modal/toast` |
| Sourced component's entrance never fires | It uses an IntersectionObserver against `window` while a virtual scroller owns scroll (Locomotive v4) | Rewrite on ScrollTrigger with `scroller:` set |
| Layout shifts when a section mounts | Sourced component has no dimensions on its media | Add width/height, then `ScrollTrigger.refresh()` |
| Hydration mismatch in Next | Sourced component reads `window` during render | Move to `useEffect`, or `dynamic(..., { ssr: false })` |
| Tailwind classes silently ignored | Two Tailwind majors, or the component's classes are outside `content` globs | One version; add the path to `content` |
| A colour, size or transform tween crawls behind the scroll | A CSS `transition` on the same property the JS is tweening — the browser animates toward every frame the library writes | One animator per property; delete the transition |
| Element animates but never lands at its end position | The rest state is a CSS percentage transform, parsed back as pixels, and only the percent unit was zeroed | `fromTo` declaring both units (`{yPercent:110, y:0}` -> `{yPercent:0, y:0}`) |
| A sourced card goes unreadable over a colour-shifting section | The card inherits `color` from `body`, which the ground shift is animating | Give surfaces their own `color: var(--ink)` rather than inheriting |
| Three cards in an `auto-fit` grid leave an empty cell | `repeat(auto-fit, minmax(...))` resolved to two columns | Explicit column count per breakpoint; a half-empty row reads as a mistake |

---

## 5. Budgets

Composition without a ceiling becomes collage. Per page:

- **2** animation libraries maximum (the GSAP/Motion split).
- **3** component sources maximum. Beyond that the visual seams show no matter
  how well each piece is normalised.
- **1** signature move. Sourced components support it; they are not it.
- **4+** device families across the scroll score, none repeated back to back
  ([devices.md](devices.md)).
- **2** font families.
- **1** accent colour.

If a page needs more than these, the page needs editing, not more sources.

---

## 6. Integration order

Sequence matters — doing this out of order is what forces rework.

1. **Token floor** committed first. Nothing is sourced before it exists.
2. **App shell**: one smooth-scroll owner, one ticker, one motion provider, one
   z-scale, reduced-motion branch. Verified working with an empty page.
3. **Static layout** with plain markup where the sourced components will go.
   The page must be readable and correct at this stage.
4. **Source and normalise one component at a time.** Run the pipeline in §3,
   commit, and look at the page before pulling the next one. Pulling five and
   normalising afterwards is how palettes leak.
5. **Motion pass** in scroll-score order.
6. **Consolidation sweep**: re-read `package.json`. Every animation dependency
   must be justified by more than one component. Remove what is not.
7. **Verify** — `doctor.mjs` catches double owners, unregistered plugins, and
   layout-thrashing tweens; `shoot.mjs` catches the visual seams
   ([verify.md](verify.md)).

---

## 7. What the user hears

Nothing in this file. They asked for a page, not a build log. Report the
outcome and any decision that costs them something real — a dependency added, a
licence to respect, a trade-off you made on their behalf. The composition work
is the job, not the news.
