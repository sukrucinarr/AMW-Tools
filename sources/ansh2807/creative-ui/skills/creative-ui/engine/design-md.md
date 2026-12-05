# DESIGN.md — the portable design system

A `DESIGN.md` is a plain-text design system document, kept in the project root,
that any coding agent reads before generating UI. The convention comes out of
Google Stitch; [voltagent/awesome-design-md](https://github.com/voltagent/awesome-design-md)
collects 70+ of them reverse-engineered from real products (Claude, Vercel,
Linear, Raycast, Supabase, Airbnb, Tesla, and a run of 90s/2000s retro webs),
each with a preview page.

It matters here for one reason: **it is the only part of the token floor that
survives leaving this skill.** The next agent, the next session, or the client's
own developer will not read `engine/`. They will read the file in the repo root.

## Read one if it exists

Before deciding anything, check:

```bash
ls DESIGN.md design.md .design/DESIGN.md 2>/dev/null
```

If a `DESIGN.md` is present, **it outranks this skill's defaults.** Its palette,
type rules, spacing, radii, elevation and guardrails are the brief. The bright
2D-motion default, the font suggestions, the accent conventions — all of it
yields. Do not "improve" a declared system; if something in it is genuinely
broken (contrast below 4.5:1, a 12px body size), say so in one line and follow
it anyway unless the user agrees to change it.

Where a `DESIGN.md` is silent — it usually says nothing about motion — the
skill's own floor fills the gap. That is the normal split: they own the look,
you own how it moves.

## Write one on every real build

After the token floor is settled (build order step 3), emit `DESIGN.md` at the
project root. It costs one file and makes every later session consistent
without re-deriving anything.

Structure, in this order:

```markdown
# DESIGN.md — <project>

## Theme
One paragraph: the atmosphere in plain words. What it should feel like,
what it is deliberately not.

## Colour
| Token | Value | Role |
Semantic roles only — ground, surface, ink, ink-muted, line, accent,
accent-ink, success/warn/danger if they exist. State the contrast pairs that
are approved and the ones that are forbidden.

## Typography
Families and where each is used. The size ramp with its clamp values.
Tracking rules by size. Line-height for display vs prose. Measure.
The headline line-count rule.

## Space and layout
The scale. Section rhythm. Gutter and container behaviour. Grid conventions.
The rule about more space above a heading than below it.

## Depth
Radii by component size. The two or three approved shadows. When elevation is
allowed at all.

## Components
Buttons (each variant, with its ink), inputs, cards, nav. State the focus
treatment once, here.

## Responsive
What actually changes at each breakpoint, not just the numbers. Which
devices collapse, stack, or drop entirely below which width (the horizontal
rail becomes a swipe; the nav rail disappears; the pointer-only tilt gets no
substitute because there is nothing to substitute it with). This is the
section most templates skip, and the one that shows up first in review — a
system with three breakpoints and no stated behaviour for any of them is not
actually responsive, just resized.

## Motion
Duration and easing tokens with their jobs. Entrance distance and stagger
ranges. What loops and what does not. The reduced-motion behaviour.

## Guardrails
The things that must never happen in this system. Be specific and blunt:
"never place ink-muted on surface", "never more than two font weights in a
row", "no gradient backgrounds", "the H1 never wraps past three lines".

## Agent prompt guide
Two or three sentences an agent can follow directly:
"Build in <language>. Use tokens, never literals. Motion is <register>.
When in doubt, choose the calmer option."
```

Keep it under ~200 lines. A DESIGN.md nobody reads to the end is a DESIGN.md
nobody follows.

## Keep the two in sync

`DESIGN.md` and the CSS `:root` block describe the same system in two formats.
When a token changes, change both in the same commit. A DESIGN.md that has
drifted from the code is worse than none, because the next agent will trust it.

## Borrowing a system

The awesome-design-md collection is a legitimate starting point when a brief
names a reference product ("make it feel like Linear", "Vercel-clean"). Take
the **structure and the discipline** — the fact that every colour has a role
and every guardrail is explicit. Do not ship another company's palette and type
stack under a client's name; that is the skin-copying failure described in
[rubric.md](rubric.md), and it is also a trademark problem, not just a taste
one.

[nexu-io/open-design](https://github.com/nexu-io/open-design)'s
`design-systems/` folder also has 150+ example brand `DESIGN.md` files —
worth a browse on the same "structure, not skin" terms, but check before
crediting anything specific to it: its own CONTRIBUTING.md discloses that
folder is synced from `awesome-design-md` by a script
(`scripts/sync-design-systems.ts`), not authored there. It is the same
content mirrored, not a second source. That repo is otherwise a whole
separate desktop application (Electron, its own daemon, its own MCP install),
not a library or convention this skill wires into, and its popularity signals
did not hold up to a quick check — treat it as a browsing mirror, not an
authority.

The **nine-section shape** above (theme, colour, type, space, depth,
components, responsive, motion, guardrails, agent prompt guide) held up
against a sample of real, detailed examples in that mirror — Stripe's and
Linear's own `DESIGN.md` entries both run the same structure at ~20KB each,
which is where the added Responsive section above came from: it was the one
heading present in both real-world examples and missing from this file.
