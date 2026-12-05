---
name: creative-ui
description: >
  Turns a brief into an interface that looks designed rather than generated:
  real layout craft, a considered type and colour system, and motion that means
  something. Picks its own approach from the request, sources what already
  exists instead of rebuilding it, holds an accessibility and performance floor,
  and verifies the result before reporting. Use for landing pages, portfolios,
  product pages, marketing sites and redesigns — and for "make this look
  premium", "this looks like a template", "make it feel expensive", "award
  quality", "animate this page", "smooth scroll", "parallax", "pinned section",
  "horizontal scroll", "scroll animation", "scrollytelling", "text reveal",
  "page transition", "3D hero", "make the landing page move", or any request
  where an interface has to look and move like someone with taste built it.
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, WebFetch, AskUserQuestion
---

# creative-ui

Motion is not decoration bolted onto a finished page. It is the second half of
the layout: it tells the visitor what is related, what just changed, and where
they are. A page whose motion was added last always reads as added last.

Everything the build needs is in `engine/`, read on demand rather than all at
once.

**Operating discipline: the engine is internal.** Do not list these files, name
the libraries as a menu, or explain the machinery to the user unless they ask a
direct technical question. Report what you built and what you verified, not
which reference you opened. The output is the product; the stack is an
implementation detail.

## The one-screen stack map

Pick by **job**, not by preference. Mixing all five animation libraries in one
project is the most common failure in this space.

| The job | Reach for | Never |
|---|---|---|
| Scroll drives a timeline (pin, scrub, snap, horizontal rail) | **GSAP + ScrollTrigger** — [timeline.md](engine/timeline.md) | CSS `animation-timeline` alone in production; Safari support is still partial |
| The wheel should feel weighted, not notchy | **Lenis** — [smooth.md](engine/smooth.md) | Two smooth-scroll libraries at once |
| Inheriting a `data-scroll` / `data-scroll-speed` codebase | **Locomotive Scroll** — [legacy.md](engine/legacy.md) | Starting a new project on it — v5 wraps Lenis; use Lenis directly |
| Component enter/exit, layout shifts, gestures, React state to motion | **Motion** — [state.md](engine/state.md) | GSAP for React list reordering; `layout` does it in one prop |
| A standalone widget/embed that should not carry GSAP's weight, or the user names it | **anime.js** — [anime.md](engine/anime.md) | Adding it beside GSAP on the same page — pick one engine |
| Real geometry, materials, lights, shaders | **Three.js / R3F** — [spatial.md](engine/spatial.md) | Three.js for something a CSS transform can do |
| You need a nav, marquee, bento, dock, testimonial wall, or a named effect | **Source it** — 21st.dev, React Bits, Skiper UI, Kokonut UI, VengeanceUI — [sourcing.md](engine/sourcing.md) | Hand-rolling a component that already exists well |
| Deciding if the page is any good | [taste.md](engine/taste.md) + [rubric.md](engine/rubric.md) | Shipping on vibes |
| A `DESIGN.md` exists, or the system must outlive this session | [design-md.md](engine/design-md.md) | Overriding a declared design system with your own defaults |
| Deciding what each scroll beat *does* | [devices.md](engine/devices.md) | The same device five times in a row |
| Deciding what each section *is shaped like* | [skeletons.md](engine/skeletons.md) | The same centered-stack skeleton for every section |
| Making it fast and safe | [perf.md](engine/perf.md) | Shipping without `prefers-reduced-motion` |
| **Two or more of the above in one project** | **[compose.md](engine/compose.md)** | Letting each source keep its own owner, tokens, and timing |
| Proving it works | [verify.md](engine/verify.md) | "It should work" |

Copy-paste implementations of the named moves are in
[recipes.md](engine/recipes.md). Check there before writing an effect from
scratch.

## Auto-pick: do not interview

**This skill decides the stack itself.** Read the request, run the table below,
state the picks in one line, and build. Do not present a menu, do not ask the
user which animation library they want, and do not ask questions whose answer
you can infer from the brief or the repo.

Step 1 — **read the repo** (2 checks, always, before deciding):

```bash
cat package.json 2>/dev/null | grep -E '"(gsap|lenis|locomotive-scroll|motion|framer-motion|three|@react-three/fiber|next|react|vue|svelte|astro|tailwindcss)"'
grep -rl "data-scroll\|ScrollTrigger\|useGSAP\|ReactLenis" --include=*.{js,jsx,ts,tsx,html,vue,svelte} . 2>/dev/null | head
```

An existing dependency wins over every preference below. Do not add a second
animation library to a project that already has one that can do the job.

Step 2 — **score the request**. Every trigger that fires adds its library:

| If the request contains | Auto-add |
|---|---|
| scroll, parallax, pin, sticky section, scrub, horizontal, reveal on scroll, scrollytelling, timeline, "as you scroll" | GSAP + ScrollTrigger |
| smooth scroll, buttery, weighted, momentum, "feels heavy", "like Awwwards sites scroll" | Lenis |
| React/Next present **and** the motion is component-level: modal, tabs, list reorder, drawer, hover card, page transition, gesture, drag | Motion (`motion/react`) |
| 3D, model, GLB/GLTF, shader, particles, globe, WebGL, "depth", "camera" | Three.js (R3F if React) |
| nav, hero block, bento, marquee, dock, pricing table, testimonial wall, footer, "component for X" | Component source pass — 21st.dev -> React Bits -> Skiper UI -> Kokonut UI -> VengeanceUI |
| shimmer/scramble/blur text, particle field, aurora or gradient background, tilt card, "cool effect" | React Bits effect pass |
| one small polished interaction — a button, a card, an input, not a whole section | Kokonut UI pass |
| existing `data-scroll` attributes found in step 1 | Locomotive (stay on it, do not migrate unasked) |
| text reveal, kinetic type, split lines, word-by-word | GSAP SplitText |
| "a standalone widget", "embeddable", "a microsite", "keep it tiny", or anime.js named directly | anime.js instead of GSAP — never both |
| "premium", "Awwwards", "agency", "make it feel expensive", "not a template" | taste.md + rubric.md, always |

Step 3 — **resolve conflicts** with these fixed rules, silently:

- GSAP and Motion both scored: GSAP owns scroll-linked work, Motion owns
  component state. That split is allowed. If only one is needed, drop the other.
- Lenis and ScrollSmoother both scored: Lenis wins unless the project already
  has ScrollSmoother.
- Lenis and Locomotive both scored: whichever already exists; Lenis if neither.
- Three.js scored but a CSS transform or a video would do it: drop Three.js.
- anime.js and GSAP both scored: this should not happen from the table above,
  but if it does, GSAP wins on anything already using ScrollTrigger; anime.js
  only wins on a genuinely standalone widget that never touches the rest of
  the page's scroll. Never ship both.
- Nothing scored: bright 2D motion floor — GSAP + Lenis, no 3D.

More than one source in play means **[compose.md](engine/compose.md) is now
mandatory**, not optional. It carries the single-owner rules, the
library-consolidation moves, the eight-step normalisation every sourced
component passes through, and the structural-conflict table. Composition is the
skill's actual job: pieces from four places, arriving as one page, with one
scroll owner, one token floor, and one timing scale.

Step 4 — **record the picks internally and start**. Write the stack line into
your own working notes, not into the reply:

> *(internal) Scroll timeline + smooth scroll owner; sourced nav and pricing
> block; no 3D; motion register: measured.*

What the user sees is the design read and then the work — one line, in their
language, about the page rather than the tooling:

> *Reading this as: a product landing page for design-conscious buyers, warm
> editorial language, measured motion. Building it now.*

Name a library to the user only when they ask, when a dependency is being added
to their `package.json` and they should know, or when a licence or bundle-size
decision is theirs to make.

### The one optional question

Ask **at most one**, only when the answer changes the build materially and the
brief genuinely does not contain it, and only via `AskUserQuestion` with real
options so it is one click. Always include a sensible default marked
`(Recommended)` so silence is answerable. Good candidates, in priority order:

1. Aesthetic direction, when the brief has no vibe words at all —
   *calm editorial / premium-minimal / kinetic-type / maximalist*.
2. Whether the page gets a real 3D scene, when 3D scored but the cost is
   material — *3D hero / video-backed / pure 2D motion (Recommended)*.
3. Assets — *use my footage and photos / generate placeholders / no imagery*,
   when the design read depends on whether real assets exist.

Never ask about: which animation library, whether to use smooth scroll, whether
to respect reduced motion, whether to use tokens, or approval to begin.

## Default direction

Unless the brief says otherwise, build **bright, smooth, 2D motion**: light
ground, high-contrast type, generous air, transforms and opacity moving with
weight. Dark cinematic scroll-through-a-3D-world is a *choice*, not the house
style, and it is the single most over-applied look in AI-generated pages.

The dial, from calm to loud: `editorial -> premium-minimal -> kinetic-type ->
playful -> maximalist -> brutalist`. The brief picks the notch. Do not drift up
the dial because a louder page is more fun to build.

## The build order

Motion added last never lands. Follow this order.

1. **Design read + auto-pick.** Two lines, before any code. The read:
   *"Reading this as: `<page kind>` for `<audience>`, `<vibe>` language, leaning
   `<aesthetic family>`, motion register `<calm | measured | kinetic>`."* Then
   the stack line from **Auto-pick** above. At most one optional question, and
   only if that section says it qualifies.
2. **Motion brief.** Three bullets, written before markup:
   - **The signature move** — the one thing this page does that a visitor would
     describe to someone else. Exactly one per page.
   - **The scroll score** — one line per section naming its skeleton and its
     device (see [skeletons.md](engine/skeletons.md) and
     [devices.md](engine/devices.md)). Adjacent sections may not share either.
   - **The rest state** — what the page looks like with JS disabled and with
     `prefers-reduced-motion: reduce`. Both must be a complete, readable page.
3. **Token floor first.** Space scale, type ramp, color, radii, easing, and
   durations as CSS custom properties before a single component. Motion
   constants live here too — see [taste.md](engine/taste.md). If the project
   already has a `DESIGN.md`, **it outranks every default here**; if it does
   not, write one once the floor is settled. See
   [design-md.md](engine/design-md.md).
4. **Source components.** Search before hand-rolling
   ([sourcing.md](engine/sourcing.md)), then run every piece through the
   normalisation pipeline in [compose.md](engine/compose.md) — one at a time,
   committed one at a time. Never paste a component with its own palette,
   timing, or scroll owner still attached.
5. **Static page.** Real semantic HTML, correct heading order, working focus
   states, final copy. It must be shippable with zero animation.
6. **Motion pass.** Now add GSAP/Motion/Lenis, one section at a time, in the
   order of the scroll score.
7. **Perf and a11y pass.** [perf.md](engine/perf.md) — budget,
   reduced motion, cleanup, DPR clamp, layer count.
8. **Verify.** `scripts/shoot.mjs` for a scroll strip, `scripts/doctor.mjs` for
   the static scan. Read [verify.md](engine/verify.md). Report the actual
   output, including what failed.

## Hard rules

These are not preferences. A build that breaks one of them is not finished.

1. **One owner per concern.** One smooth-scroll library, one RAF clock, one
   token floor, one type scale, one icon set, one Tailwind version, one 3D
   context. Two of anything on that list is the defect, whichever source
   brought the second one. Full table in [compose.md](engine/compose.md).
2. **Sync, never race.** If Lenis and ScrollTrigger are both present, they share
   one ticker. The exact wiring is in [smooth.md](engine/smooth.md) and it is
   not optional.
3. **Transform and opacity only** in anything scroll-linked or looping.
   Animating `width`, `height`, `top`, `left`, `margin`, or `box-shadow` per
   frame is a layout thrash. Use `scale`, `translate`, `clip-path`, and
   `filter` deliberately.
4. **`prefers-reduced-motion` is a branch, not a mute.** Instant-reveal every
   entrance, kill every scrub, keep every piece of content reachable. A page
   that is blank under reduced motion is broken, not restrained.
5. **Every animation is cleaned up.** `ScrollTrigger.kill()`, `ctx.revert()`,
   `lenis.destroy()`, `renderer.dispose()`. In React, use `useGSAP` from
   `@gsap/react` and let it revert on unmount.
6. **Nothing animates on load above the fold except one thing.** A hero where
   six elements stagger in is a loading screen wearing a costume. LCP text
   should be painted, not faded in.
7. **Motion has a source and a destination.** Elements enter from where they
   logically come from. Random 40px-from-below on everything is the tell of a
   generated page.
8. **Durations come from the token scale**, not from feel-per-element. Micro
   120-200ms, UI 200-320ms, section entrance 400-700ms, cinematic beat up to
   1200ms. Nothing decorative runs longer than 1200ms.
9. **No infinite loop above the fold.** Ambient loops belong in the middle of a
   page, capped at two per page, and pause when off-screen.
10. **Verify before you claim.** Screenshots or console output, not adjectives.

## Anti-slop list

Reach past these deliberately. Each one is a statistical default, and each one
is instantly readable as machine-made:

purple/indigo gradient on near-black · centered hero over a mesh blob · three
equal feature cards · glassmorphism on every surface · Inter + slate-900 ·
`fadeInUp` on every element with the same 40px offset and 0.1s stagger ·
`SECTION 01 / QUESTION 05` meta-labels · "Scroll to explore" nudge · a 6-line
wrapped H1 caused by a narrow container · marquee of grey logo SVGs · a counter
that counts up for no reason · emoji used as icons · a testimonial card with a
generated avatar.

Fixes for the layout half of this list are in
[taste.md](engine/taste.md); fixes for the motion half are in
[recipes.md](engine/recipes.md).

## Scripts

Run from the skill directory; all three are dependency-light Node ESM.

```bash
node scripts/scaffold.mjs --name my-site --stack vanilla-gsap-lenis
```

Writes a working starter with the token floor, Lenis-to-GSAP sync,
reduced-motion branch, and one scroll device already wired. Stacks:
`vanilla-gsap-lenis`, `next-gsap-lenis`, `next-motion`, `three-r3f`.

```bash
node scripts/doctor.mjs ./path/to/project
```

Static scan for the failure modes above: unregistered GSAP plugins, missing
Lenis RAF loop, double smooth-scroll, per-frame layout properties, missing
reduced-motion branch, missing cleanup, unclamped DPR, `ScrollTrigger.refresh()`
missing after image loads. Exits non-zero on any error-level finding.

```bash
node scripts/shoot.mjs http://localhost:3000 --shots 8 --out ./shots
```

Drives a real scroll through the page with Playwright, captures a strip of
frames plus every console error, and writes `report.json`. Requires
`npx playwright install chromium` once.

## Attribution (internal)

Upstream credits for everything this engine draws on live in
[engine/CREDITS.md](engine/CREDITS.md). Read it before publishing anything that
redistributes third-party source; it is not part of what you report to the user
during a build.
