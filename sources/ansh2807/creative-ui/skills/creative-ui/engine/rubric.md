# The Awwwards rubric

<https://www.awwwards.com> is useful here as a **scoring instrument**, not as a
moodboard. Copying the look of Sites of the Day produces the exact homogeneity
the jury marks down. Copying the *criteria* produces better pages.

## The published weighting

| Criterion | Weight | What it actually measures |
|---|---|---|
| **Design** | 40% | Layout, type, color, imagery, consistency, craft at every breakpoint |
| **Usability** | 30% | Navigation, clarity, speed, accessibility, does it work on a phone |
| **Creativity** | 20% | Originality of the idea and its execution — not the number of effects |
| **Content** | 10% | Copy, imagery, information architecture, is there anything to read |

Two things follow immediately, and most AI-generated "Awwwards-style" pages get
both backwards:

1. **Usability outweighs creativity by 10 points.** A page that hijacks scroll,
   hides the nav, and takes 6 seconds to load cannot win on effects.
2. **Design is 40% and it is craft, not novelty.** Consistent spacing, a real
   type ramp, and one coherent palette across every breakpoint score higher than
   any single clever interaction.

Score honestly out of 10 per criterion, weighted. Under 6.5 overall means the
page is not ready regardless of how good the hero looks.

## What actually distinguishes winning work

- **One idea, executed completely.** Winners have a single organising concept —
  a material, a mechanic, a metaphor — applied consistently to nav, transitions,
  cursor, type, and empty states. Losers have six unrelated effects.
- **Custom typography.** The type is the design in most award work. A distinctive
  face, real tracking work, deliberate line breaks, and text that participates
  in the motion rather than sitting above it.
- **Considered empty and loading states.** The preloader, the 404, the cursor,
  the scrollbar. Award-level work treats these as design surface. It is also
  where you can put personality without harming usability.
- **Sound and haptics are optional and always muted by default.** Unmuted audio
  is an instant usability penalty.
- **The mobile version is designed, not squeezed.** Roughly half of jury
  browsing is mobile. A pinned horizontal rail that becomes a broken stack on a
  phone loses more than it gained.
- **It loads.** Heavy WebGL heroes still win, but they win with a poster frame,
  a progressive load, and a real fallback.

## Honours tiers, for calibration

- **Honorable Mention** — competent, well-crafted, nothing wrong. Most
  professional agency work lands here.
- **Site of the Day** — the above plus one genuinely memorable idea.
- **Site of the Month / Year** — an idea that changes how people build for a
  while.

Aim at Honorable Mention as the floor: nothing broken, nothing default,
everything consistent. The signature move is the reach for SOTD.

## Reading award sites without copying them

When the user references an award-winning site, extract the **mechanic**, not
the skin:

| Do not copy | Extract instead |
|---|---|
| The dark palette and the neon accent | The contrast ratio between ground and accent, and how rarely the accent appears |
| The specific 3D scene | Why 3D was the right medium for that product |
| The horizontal rail | What made side-travel meaningful for that content |
| The custom cursor | That every interactive element had a distinct, legible state |
| The preloader | That perceived load time was designed rather than endured |

Then apply the mechanic to this brief. A page that borrows a mechanic looks
inspired; a page that borrows a skin looks like a clone, and the clone is always
worse because it is missing the reason.

## The tell-someone test

Finish the sentence: *"It's the site where ___."* Fill it with something a
visitor experienced, not a technique you used.

- Fails: "It's the site with GSAP pinning and a WebGL hero."
- Passes: "It's the site where the pour never stops until you get to the price."

If the sentence can only be completed with a library name, the page has no idea
in it yet, and no amount of polish will fix that.
