# DESIGN.md — Creative UI marketing page

Plain-text design system for `docs/index.html`, following the
[voltagent/awesome-design-md](https://github.com/voltagent/awesome-design-md)
convention: a coding agent reads this before touching the page and matches it,
rather than re-deriving a system from scratch every session.

## Theme

Bright, warm-white, editorial. Kinetic type carries the voice; a live shader
ground gives the hero depth without going dark or cinematic. Two dark sections
punctuate the page as contrast beats, not as the default register. Deliberately
**not** the near-black + purple-gradient look — see Guardrails.

## Colour

| Token | Value | Role |
|---|---|---|
| `--bg` | `#fbfaf8` | Page ground (light sections) |
| `--surface` | `#fff` | Cards, panels |
| `--ink` | `#14100c` | Primary text, light sections |
| `--ink-2` | `#6b6259` | Secondary text |
| `--ink-3` | `#9a9189` | Tertiary / eyebrow / meta |
| `--line` | `#e7e2da` | Borders, hairlines |
| `--accent` | `#1b3cf0` | The one accent. Used for the strike, the CTA hover, the progress bar — never decoratively |
| `--dark` | `#0d0c0b` | Dark-section ground |
| `--dark-ink` | `#f6f3ee` | Dark-section primary text |
| `--dark-ink-2` | `#9a9189` | Dark-section secondary text |
| `--dark-line` | `#2a2724` | Dark-section hairlines |
| `--accent-on-dark` | `#8fa4ff` | The accent, re-valued for dark grounds — `--accent` alone drops below 3:1 on near-black |

Contrast pairs approved: ink-on-bg, dark-ink-on-dark, accent-ink (`#fff`) on
accent. Forbidden: `--ink-3` on `--dark` (fails 3:1), `--accent` (light-mode
value) directly on `--dark`.

## Typography

- Display: `"Century Gothic", "Questrial", "Satoshi", "Cabinet Grotesk",
  system-ui, sans-serif` — headlines, section titles, capability card titles.
- Text: `system-ui, -apple-system, "Segoe UI", sans-serif` — body copy.
- Mono: `"SF Mono", ui-monospace, "Cascadia Mono", "Consolas", monospace` —
  eyebrows, terminal, stats, nav-rail labels.
- Size ramp: `--t-xs` through `--t-3xl`, all `clamp()`-based. The H1 is
  `clamp(2.5rem, 7.6vw, 6.6rem)` and must hold to 2–3 lines at every width —
  verified, not assumed.
- Tracking: `--track-tight: -.05em` on display; body untracked.
- Line-height: `.9` on display, `1.6` on body.

## Space and layout

4px-base scale, `--s-1` through `--s-11`. Section rhythm is
`--section: clamp(5rem, 11vw, 11rem)`. Gutter is `--gutter: clamp(1.25rem,
5vw, 5rem)`. More space above a heading than below it, everywhere.

Ten sections, four device families, no two adjacent sections share one:
kinetic hero → velocity marquee band → strike wall (ground shift) → drag
comparison → pinned three-beat stage → capability grid → spotlit orb panel →
horizontal rail → typing terminal + odometer → mask-reveal receipts → static
close.

## Depth

- Radii: `--r-sm: 6px`, `--r-md: 14px`, `--r-lg: 26px`, `--r-full: 999px`.
- Two shadows only: `--shadow-1` (resting cards), `--shadow-2` (hover /
  elevated). No third weight.
- Elevation implies interactivity — a card that isn't clickable doesn't get
  `--shadow-2` on hover.

## Motion

- Tokens: `--d-micro: 140ms` (hover/focus), `--d-ui: 260ms` (menus, reveals
  the size of a card), `--d-enter: 560ms` (section entrances), `--d-beat:
  900ms` (one cinematic moment, used sparingly).
- Easing: `--e-out` (`cubic-bezier(.22,1,.36,1)`) is the default for anything
  entering; `--e-inout` for movement between two rest states.
- **GSAP owns anything scroll-linked**: ScrollTrigger batches, the pinned
  stage, the horizontal rail, the mask reveal, the strike-through.
- **Motion (motion.dev) owns state a user action just changed**: the
  copy-to-clipboard feedback pop on the install chip is the one deliberate
  example — a spring, not an eased tween, because it is a direct response to a
  click rather than a position on the scrollbar. See `engine/compose.md`'s
  single-owner rule; this page is the demonstration of it, not an exception.
- Decorative GPU layers (the hero shader field, the orb) are capped at 30fps —
  ambient motion doesn't need 60, and the saved budget goes to scroll
  smoothness, which is perceptible.
- Reduced motion is a branch, not a mute: every entrance is instant, the
  shader ground and particles do not initialise, the terminal prints fully
  typed, the odometer shows its final digits immediately. Verified with the OS
  setting actually enabled, not assumed from the CSS.

## Guardrails

- No purple-on-black gradient. No centered hero over a mesh blob. No three
  equal feature cards. No glass on every surface. Not Inter, not `slate-900`.
- The H1 never exceeds 3 lines at 1440, 1024, or 390px.
- Every dark section is registered via `data-dark` so the header and the nav
  rail invert over *all* of them, not just the first — a second dark section
  added later must not silently break contrast again.
- One smooth-scroll owner (Lenis), one shared GSAP ticker, one live WebGL
  context on this page (particles ride inside it — see `engine/perf.md`).
- Every pointer-only device (drag comparison, magnetic buttons, spotlight,
  orb pointer-follow) has a working non-pointer path: touch drag, keyboard
  arrows, or an instant fallback under reduced motion.

## Agent prompt guide

Build in plain HTML/CSS/vanilla JS matching this file — no framework, no
build step, `docs/index.html` is the whole deployable artifact. Import
`skills/creative-ui/effects/*.js` for motion rather than re-deriving GSAP
wiring inline. When in doubt between two aesthetic options, choose the
calmer, brighter one and verify the result at 1440 / 390 / reduced-motion
before calling it done.
