# Component sources — source it, do not hand-roll it

Navigation, hero blocks, marquees, bento grids, testimonial walls, pricing
tables, docks, accordions, carousels, text effects, animated backgrounds — all
of these exist in good, already-animated versions. Every hour spent
hand-writing one is an hour not spent on the thing that makes the page specific.

**Rule: search before you write.** Write from scratch only when nothing fits, or
when the component *is* the signature move.

## Search order

Go down this list and stop at the first good fit. Do not open all three and
compare for twenty minutes.

| # | Source | Best for | Stack it assumes |
|---|---|---|---|
| 1 | **[21st.dev](https://21st.dev)** | Widest catalogue, shadcn-native, MCP-searchable | React + Tailwind + shadcn, often `motion/react` |
| 2 | **[React Bits](https://github.com/DavidHDev/react-bits)** | Text animations, animated backgrounds, 3D/interactive bits — the effect-level pieces the others are thin on | React; ships JS-CSS, JS-TW, TS-CSS, TS-TW variants |
| 3 | **[Skiper UI](https://skiper-ui.com/components?source=free)** | Motion-heavy hero and scroll blocks, carousels, marquees, stacked-card decks | React + Tailwind + `framer-motion` **and** `gsap` |
| 4 | **[Kokonut UI](https://kokonutui.com)** | Polished small interactions — particle buttons, liquid-glass cards, shimmer text, AI-prompt inputs | React 19 + Tailwind 4 + `motion`, shadcn-registry install |
| 5 | **[VengeanceUI](https://github.com/Ashutoshx7/VengeanceUI)** | Landing-page sections, portfolio blocks, SaaS heroes, animated navbars | React + TS + Tailwind + Framer Motion (Next.js/Vite), MIT, copy-paste |

Rough split in practice: **21st** for interface furniture, **React Bits** for
the effect on top of it, **Skiper** for a whole scroll block, **Kokonut** for
one polished micro-interaction, **Vengeance** for a whole landing section.

Then, if none of those had it: shadcn/ui (primitives), Radix (unstyled
behaviour + a11y), Aceternity UI, Magic UI, Origin UI, Tailark.

---

## 1. 21st.dev

### With MCP tools (fastest)

If tools named `mcp__21st__*` are available in the session, use them:

1. `mcp__21st__search` — natural language (`"animated pricing table with
   monthly/yearly toggle"`). Returns candidates with previews.
2. `mcp__21st__get_component` — full source for the chosen one.
3. `mcp__21st__generate` — when nothing matches, generate from a prompt;
   `mcp__21st__iterate_generation` to refine.
4. `mcp__21st__get_inspiration` — browse for direction when the brief is loose.
5. `mcp__21st__search_logo` — brand logos as clean SVG/TSX instead of a base64
   blob.

Do not narrate the tool calls. Search, pick, adapt, and mention only what you
used and why.

### Without MCP

Components are shadcn-registry items:

```bash
npx shadcn@latest add "https://21st.dev/r/<author>/<component>"
```

If the project has no shadcn setup, run `npx shadcn@latest init` first, or copy
the source straight from the component page.

---

## 2. React Bits

165+ animated, self-contained React components across four families: **text
animations**, **UI elements**, **backgrounds**, and **3D / interactive**. This
is the source to hit when the page needs *an effect* rather than *a section* —
a shimmer heading, a scramble reveal, a particle field, an aurora background, a
tilted card.

Three install routes:

```bash
npx shadcn@latest add @react-bits/BlurText-TS-TW
```

or `jsrepo` for a CLI install, or copy-paste straight from the component page.

The suffix picks the variant: `-JS-CSS`, `-JS-TW`, `-TS-CSS`, `-TS-TW`. Match it
to the project you are in rather than converting afterwards — a TS project
taking the JS variant is how `any` spreads.

Dependencies are per-component and deliberately minimal, but the 3D and
background pieces pull in `three` and the motion pieces pull in an animation
library. Check before installing: a single background component is not worth a
600kb dependency the rest of the page never uses.

**Licence: MIT + Commons Clause.** Free for personal and commercial projects —
you can ship these components inside a client site without payment or credit.
The Commons Clause bars *selling the library itself* (repackaging React Bits as
a paid component library or paid template pack). Building a paid product whose
UI happens to use it is fine; selling a "premium components" bundle made of it
is not.

## 3. Skiper UI

A trusted shadcn registry, so it installs through the same CLI with a registry
namespace:

```bash
npx shadcn add @skiper-ui/skiper40
```

Peer dependencies for most components:

```bash
pnpm add clsx framer-motion lucide-react tailwind-merge react-use-measure gsap
```

Note that Skiper components can pull in **both** `framer-motion` and `gsap`.
That is fine — it matches the split in [SKILL.md](../SKILL.md) (GSAP owns
scroll, Motion owns component state) — but check which one a given component
actually uses and do not let a single carousel drag in a library the rest of
the page does not need. If the component uses GSAP, register its plugins in
your own init, not inside the component.

The free tier is filtered at `?source=free`. Pro components need a license key
configured for the shadcn CLI; do not paste pro source you do not have a
license for.

---

## 4. Kokonut UI

A shadcn-registry site (React 19 + Tailwind 4 + Next.js), 100+ free
components under MIT, plus a separate Kokonut UI Pro tier for premium
components and templates. Its strength is polish on small, self-contained
interactions rather than whole page sections — named examples worth knowing:
`particle-button`, `liquid-glass-card`, `shimmer-text`, `ai-prompt`.

```bash
npx shadcn@latest add @kokonutui/<name>
```

Peer dependencies most components assume: `motion` (the current package name
for what shipped as Framer Motion — see [state.md](state.md)), `clsx`,
`tailwind-merge`, `lucide-react`, `class-variance-authority`, and Radix
primitives for anything with dropdown/tooltip behaviour built in.

Reach for Kokonut when the brief needs one specific, well-crafted moment — a
button that reacts to the click, a card with real depth, an input that feels
alive — rather than a whole hero or nav. For that scale of piece, 21st.dev or
React Bits are the wider catalogues; Kokonut is worth checking when neither
has quite the right *finish* on a small thing.

Kokonut also ships a Claude Code MCP setup of its own
(`npx shadcn@latest mcp init --client claude`) — if that MCP is present in the
session, prefer it over hand-copying, same as the 21st.dev MCP path above.

---

## 5. VengeanceUI

MIT-licensed, copy-paste oriented: React + TypeScript + Tailwind + Framer
Motion, aimed squarely at landing pages, portfolio sections, SaaS heroes,
animated navbars, product showcases, feature sections, and testimonials.

Workflow: browse the site (<https://www.vengenceui.com/>) or the repo, copy the
component file into your project, install its imports. Because it is
copy-paste rather than a registry, **read the whole file before pasting it** —
you own it immediately, including anything it assumes about your Tailwind
config.

```bash
git clone https://github.com/Ashutoshx7/VengeanceUI   # to browse locally
```

Being MIT, attribution is not required, but a line in your README costs
nothing.

---

## Adaptation rules — non-negotiable, all sources

A pasted component that still carries its origin's design decisions is worse
than no component, because it makes the page look assembled.

1. **Strip the palette.** Every hardcoded color becomes a token. A component
   arriving with `bg-indigo-600` and `from-purple-500` gets swapped before it
   renders once.
2. **Strip the type.** Font family, sizes, tracking come from your type ramp.
3. **Re-time the motion.** Re-map durations and easings to the
   [taste.md](taste.md) motion tokens so the whole page shares one feel. This is
   the step everyone skips and it is the one that makes a page feel bought.
4. **Fix radii and shadows.** These read as brand more than color does.
5. **Delete what you do not use.** Unused variants, dead `cva` branches, props
   nothing passes. 200 lines of unreachable code you did not write is debt.
6. **Check a11y.** Registry quality varies: visible focus ring, keyboard
   operable, `aria-label` on icon-only buttons, every hover state has a focus
   twin, contrast >= 4.5:1 after your palette swap.
7. **Check reduced motion.** Most registry components animate unconditionally.
   Add the branch — see [perf.md](perf.md).
8. **Check the dependency it drags in.** Five registries, and between them
   `gsap`, `framer-motion`, and `motion` as possible peer deps. Do not end up
   with all three in one `package.json` because three different components
   each brought their own — `framer-motion` and `motion` are the same library
   under two package names; consolidate to `motion` (see [state.md](state.md)).

## When sourcing is the wrong answer

- The signature move — that one is yours by definition.
- Anything where five candidates all look like the page you are trying not to
  look like. If the grey-logo marquee fits perfectly, the problem is the
  section, not the component.
- Layout scaffolding. Grid and section rhythm come from the token floor.
