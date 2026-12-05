# The taste and UI/UX floor

Read this before writing markup, not after. Every item is a check on the
**rendered result**, not on intention — "I used a spacing scale" is not
evidence, a computed value is.

Two layers here: the taste layer (why a page reads as designed or generated)
and the UI/UX layer (why it works). The second one outranks the first: an
inaccessible page that looks incredible is a failed page.

---

## Priority order when they conflict

1. **Accessibility** — contrast >= 4.5:1 for body text, visible focus, keyboard
   reachable, alt text, no keyboard traps, motion respects `prefers-reduced-motion`.
2. **Touch and interaction** — 44x44px minimum targets, 8px+ between them,
   every action gives feedback within 100ms, never hover-only.
3. **Performance** — LCP text painted immediately, images sized to prevent CLS,
   lazy-load below the fold, no layout-thrashing animation.
4. **Clarity** — one primary action per view, obvious hierarchy, real copy.
5. **Aesthetic** — everything below.

Aesthetic never wins against the four above. If the design read demands a
hairline 11px caption in #999 on white, the design read is wrong.

---

## The token floor

Nothing gets built before this exists. Motion tokens sit in the same block as
the visual ones — that is the whole point.

```css
:root {
  /* space — 4px base, because an 8-only scale loses the useful middle steps */
  --s-1: 0.25rem;  --s-2: 0.5rem;   --s-3: 0.75rem;  --s-4: 1rem;
  --s-5: 1.5rem;   --s-6: 2rem;     --s-7: 3rem;     --s-8: 4rem;
  --s-9: 6rem;     --s-10: 8rem;    --s-11: 12rem;
  --gutter: clamp(1.25rem, 4vw, 4rem);
  --section: clamp(4rem, 10vw, 10rem);
  --measure: 68ch;

  /* type — fluid, clamped, ratio-driven */
  --font-display: "Satoshi", "Cabinet Grotesk", system-ui, sans-serif;
  --font-text: "Geist", system-ui, sans-serif;
  --t-xs: 0.8125rem;  --t-sm: 0.9375rem;  --t-base: 1.0625rem;
  --t-lg: clamp(1.25rem, 1.6vw, 1.5rem);
  --t-xl: clamp(1.75rem, 3vw, 2.5rem);
  --t-2xl: clamp(2.5rem, 5vw, 4rem);
  --t-3xl: clamp(3rem, 7vw, 6rem);
  --track-tight: -0.02em;   /* display */
  --track-normal: 0;        /* body */
  --leading-tight: 1.05;    /* display */
  --leading-body: 1.55;

  /* color — semantic names, never raw hex in components */
  --bg: #fbfaf8;  --surface: #ffffff;  --ink: #14100c;
  --ink-2: #5b544c;  --line: #e6e1da;  --accent: #1b4dff;

  /* radii + elevation */
  --r-sm: 6px; --r-md: 12px; --r-lg: 20px; --r-full: 999px;
  --shadow-1: 0 1px 2px rgb(20 16 12 / 0.06);
  --shadow-2: 0 12px 32px -12px rgb(20 16 12 / 0.18);

  /* MOTION — one scale for the whole page */
  --d-micro: 140ms;    /* hover, focus, toggle */
  --d-ui: 260ms;       /* menu, tooltip, accordion */
  --d-enter: 560ms;    /* section reveal */
  --d-beat: 900ms;     /* one cinematic moment, used sparingly */
  --e-out: cubic-bezier(0.22, 1, 0.36, 1);      /* default: exits fast, lands soft */
  --e-inout: cubic-bezier(0.65, 0, 0.35, 1);    /* between two rest states */
  --e-spring: cubic-bezier(0.34, 1.56, 0.64, 1);/* one accent, not a habit */
  --lift: -3px;        /* the standard hover translate */
}

@media (prefers-reduced-motion: reduce) {
  :root { --d-micro: 1ms; --d-ui: 1ms; --d-enter: 1ms; --d-beat: 1ms; }
}
```

Every duration in JS reads from this scale too — `getComputedStyle` it, or
mirror the numbers in one constants file. Two sources of truth for timing is how
a page ends up feeling subtly inconsistent with no visible cause.

---

## Spacing

Rhythm comes from the contrast between tight and generous, never from one value
repeated until everything weighs the same. If you cannot point at which
intervals are tight and which are the breaks, the page has no rhythm.

- **More space above a heading than below it.** The gap belongs to the boundary
  between sections, not to the heading-body pair. Getting this backwards is the
  most common spacing error and it makes a page read as a list.
- Section padding is fluid. 8rem of padding on a 375px screen is a scroll tax.
- Group by proximity before reaching for a container. If you added a border to
  show two things are related, the spacing was wrong first.
- Full-bleed media goes edge to edge; text never does.
- Optical, not mathematical — equal computed padding around shapes of uneven
  visual weight looks wrong. Correct against the render.

## Typography

- **Two families maximum.** Display carries voice, text carries prose. A third
  is a costume.
- **Tracking tightens as size grows.** A face at 6rem with default tracking
  reads amateur. `--track-tight` on display, normal on body.
- **The H1 is 2-3 lines. Never 4+.** A 6-line wrapped headline is almost always
  caused by a narrow container, not by long copy. Widen the container
  (`max-w-5xl`, `max-w-6xl`, or full width with generous gutters) and drop the
  clamp floor. This is the single most reliable tell of a generated page.
- Body copy sits at 60-75 characters. `--measure`.
- Body text >= 16px. Line-height 1.5+ for prose, 1.05-1.15 for display.
- Not Inter. Not `slate-900`. Both are correct choices that have become
  invisible defaults. Satoshi, Cabinet Grotesk, Geist, General Sans, Instrument
  Sans, Söhne, or a real serif for editorial work.
- Numerals: `font-variant-numeric: tabular-nums` on anything that changes.

## Color

- Semantic tokens only. A component that names `--accent` survives a rebrand; a
  component that names `#1b4dff` does not.
- **Default to a light ground.** Bright, warm-white, high-contrast ink. Dark
  mode is a mode, not the design. Near-black + purple gradient is the single
  most recognisable AI-page signature.
- One accent, used for one job (action). If everything is accented nothing is.
- Neutrals carry a temperature. A warm ink on a warm white reads considered; a
  pure `#000` on pure `#fff` reads unfinished.
- Contrast: 4.5:1 body, 3:1 large text and UI borders. Check it, do not estimate
  it.

## Layout

- Pick a grid and let things break it deliberately. A page where every section
  is a centered `max-w-6xl` stack is a template regardless of its contents.
- Vary section architecture: full-bleed, asymmetric split, offset editorial,
  dense grid, single centered statement. Adjacent sections should not share a
  skeleton.
- Bento grids must be **gapless and complete** — no orphan empty cell. If the
  content does not fill the grid, the grid is the wrong shape.
- Buttons: dark ground -> light text, light ground -> dark text. Invisible
  button text is a failure, not a style.
- No `SECTION 01` / `QUESTION 05` meta-labels. No "scroll to explore" nudge.

## Motion taste

- **One signature move per page.** Everything else supports it.
- Motion has a source and a destination. A card that expands should grow from
  where it was, not fade in from 40px below like everything else.
- Entrances: 12-32px of travel, not 60-100px. Big travel reads as a slideshow.
- Stagger 40-80ms. Above ~120ms the list feels like it is loading.
- Hover: `translateY(var(--lift))` plus a shadow step, in `--d-micro`. Not
  scale-1.1, not a color rave.
- Nothing decorative loops above the fold. Max two ambient loops per page, both
  paused off-screen.
- Under `prefers-reduced-motion`, everything arrives instantly and nothing is
  lost. Test it by actually enabling the OS setting.

---

## Pre-flight check

Run every item before calling a build done. Any "no" is a fix, not a note.
Tiered so a build cut short under real time pressure still ships something
defensible: never skip P0, P1 is what separates designed from assembled, P2 is
the last coat.

**P0 — blocking.** A build that fails any of these is not finished, full stop;
these are accessibility and functional floors, not taste calls.

- [ ] Page is complete and readable with JS disabled
- [ ] Page is complete and readable with reduced motion on
- [ ] Every interactive element has a visible, non-default focus ring
- [ ] Every hover state has a focus twin; nothing is hover-only
- [ ] Body text >= 16px, measure <= 75ch, contrast >= 4.5:1
- [ ] Touch targets >= 44x44 with >= 8px separation
- [ ] Zero horizontal scroll at 320px
- [ ] Images have width/height or aspect-ratio; CLS is 0
- [ ] Console is clean after a full scroll

**P1 — the actual point.** These are what "looks designed" versus "looks
generated" turns on. Skipping them under time pressure produces a page that
works but reads as a template.

- [ ] H1 is 2-3 lines at 1440px, 390px, and 768px
- [ ] No two adjacent sections share a layout skeleton or a motion device
- [ ] Nothing from the anti-slop list in [SKILL.md](../SKILL.md) survives

**P2 — polish.** Real, worth doing, the first thing to defer if time runs out.

- [ ] Every duration traces back to a token
