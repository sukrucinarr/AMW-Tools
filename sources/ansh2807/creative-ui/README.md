<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/brand/cover.png">
  <img src="assets/brand/cover.gif" alt="Creative UI — original animated project artwork by Ansh Kalra" width="1200">
</picture>

# Creative UI

**Interfaces with a point of view.** A design skill and toolkit for considered layouts, purposeful motion, and browser-based visual verification.

[Live experience](https://ansh2807.github.io/creative-ui/) · [Install](#install) · [Examples](#what-comes-out) · [Tools](#the-tools-it-ships-with)

<sub>Design systems · Motion · JavaScript · Claude Code</sub>

---

## See what it builds →](https://ansh2807.github.io/creative-ui/)

<br>

[![Live demo](https://img.shields.io/badge/live-demo-1b3cf0?style=flat-square)](https://ansh2807.github.io/creative-ui/)
[![License](https://img.shields.io/badge/license-MIT-14100c?style=flat-square)](LICENSE)
[![Claude Code](https://img.shields.io/badge/Claude%20Code-skill%20%2B%20plugin-1b3cf0?style=flat-square)](https://claude.com/claude-code)
[![Node](https://img.shields.io/badge/node-%E2%89%A518-6b6259?style=flat-square)](https://nodejs.org)
[![Zero config](https://img.shields.io/badge/setup-one%20command-6b6259?style=flat-square)](#install)

</div>

<br>

## Install

```bash
/plugin marketplace add ansh2807/creative-ui
```

```bash
/plugin install creative-ui@creative-ui
```

<details>
<summary>Or drop the skill in directly</summary>

<br>

```bash
git clone https://github.com/ansh2807/creative-ui
cp -r creative-ui/skills/creative-ui ~/.claude/skills/
```

</details>

<br>

## Use it

No command to remember. It triggers on the work:

> build a landing page for a small-batch coffee roaster

> this page looks like a template — fix it

> make the pricing section feel expensive

> animate the hero, something people will remember

> redesign this portfolio, keep the content

<br>

## What it actually does

| Approach | What it means |
|---|---|
| **Reads the room first** | Page kind, audience, vibe, constraints. States the design read in one line, then builds. No questionnaire, no menu of options — and at most one question, only when the answer genuinely changes the work. |
| **Designs on a floor, not on vibes** | A real space scale, type ramp, colour system and motion scale exist before the first component does, so the fiftieth element still matches the first. |
| **Moves with a point** | Motion that shows what changed and where you are. Never decoration, never the same entrance on every element, never more than one thing competing for the hero. |
| **Refuses the defaults** | Purple-on-black gradients, three equal feature cards, six-line headlines, glass on everything, the same fade-up on repeat. It reaches past the statistical middle on purpose. |
| **Composes without collisions** | Pieces from several places arrive as one page: one scroll owner, one token floor, one timing scale. Nothing keeps its origin's palette. |
| **Ships a real effects runtime** | Not descriptions of effects — 22 working ones it drops in and wires up. A pointer- and velocity-reactive shader ground, a noise-displaced 3D object, film grain, line splitting that survives nested markup, a drag comparison, a spotlight, a self-typing terminal, an odometer, magnetic controls, a reporting cursor, scramble, velocity-reactive marquee, tilt, parallax, drag-with-inertia. Every one returns a `destroy()`, animates only compositable properties, and stands down under reduced motion. |
| **Holds a hard floor** | Contrast, focus states, touch targets, reduced motion, layout stability. Part of the build, not a finishing pass. |
| **Checks its own work** | Drives the page, screenshots it at several positions and widths, reads the console, and reports what it actually saw — including what failed. |

<br>

## What comes out

**[This page](https://ansh2807.github.io/creative-ui/) was built by the skill, for the skill** — brief to shipped, including the part where it caught its own mistakes. The ground is a live shader that answers your pointer and how hard you scroll; the headline strikes out its own word; grab the chip in the hero and throw it.

<a href="https://ansh2807.github.io/creative-ui/"><img alt="The hero: the page strikes out its own word, a physics toy sits beside it" src="assets/preview-hero.png" width="100%"></a>

<table>
<tr>
<td width="50%"><img alt="A dark section where the page's own design clichés strike themselves out as you scroll" src="assets/preview-wall.png"></td>
<td width="50%"><img alt="A draggable comparison between a default template and a decided one, mid-drag" src="assets/preview-compare.png"></td>
</tr>
<tr>
<td><sub><b>It refuses on purpose</b> — the clichés it won't ship, crossed out one by one, ending on the line everything else on the page argues for.</sub></td>
<td><sub><b>Drag the line</b> — same brief, same content, same layout. Only the decisions differ. One idea a visitor could describe to someone else.</sub></td>
</tr>
</table>

<table>
<tr>
<td width="62%"><img alt="Nine capabilities stated as outcomes, each card lighting under the pointer" src="assets/preview-caps.png"></td>
<td width="38%"><img alt="The same page at 390px, designed rather than squeezed" src="assets/preview-mobile.png"></td>
</tr>
<tr>
<td><sub><b>Ask for the outcome</b> — every capability is stated as what you get, not which library provides it. The method is the skill's problem.</sub></td>
<td><sub><b>390px</b> — designed, not squeezed. The nav rail and the physics toy step aside; pointer-only effects get a touch answer.</sub></td>
</tr>
</table>

<sub>Frames captured by the skill's own verification pass — not mockups.</sub>

<br>

## The tools it ships with

Three dependency-light Node scripts. Use them with the skill or on their own.

```bash
npm run new -- --name my-site --stack vanilla
```

A starting point that is already wired correctly — token floor, reduced-motion branch, cleanup, and one scroll device working. Four stacks: `vanilla`, `next-scroll`, `next-state`, `spatial`.

```bash
npm run doctor -- ./my-site
```

Static scan for the things that quietly break interfaces: two libraries fighting over the same scroll, animation that forces layout every frame, motion with no reduced-motion branch, measurements taken before images load, cleanup that never happens.

```bash
npm run shoot -- http://localhost:3000 --shots 8 --out ./shots
```

Drives a real scroll, captures a strip of frames plus every console error and failed request, and flags dead scroll and unreachable page bottoms.

Both checks exit non-zero when something is wrong, so they drop straight into CI.

<details>
<summary><b>They found three real bugs in this repo's own starter</b></summary>

<br>

Written down because they are invisible in any single screenshot, and every one of them ships in production sites regularly:

- A headline that never arrived, 93px short, because a CSS percentage rest state was parsed back as pixels and only one unit was zeroed.
- A background colour crawling seconds behind the scroll, because CSS and JS were both animating the same property.
- White cards going unreadable over a colour-shifting section, because they inherited ink instead of declaring it.

And eighteen more while building and hardening the page above, caught the same way — twenty-one in total. A sample:

- A header that went invisible crossing the dark section.
- A strike-through accent that fell below 3:1 on near-black.
- `place-items: center` shrink-wrapping a pinned section, collapsing the copy to a narrow column that `max-width` could never widen.
- Header contrast wired inside the motion branch — so anyone browsing with reduced motion got an illegible header. Contrast is not an effect; it now runs without any animation library at all.
- A text splitter that rebuilt from `textContent` and silently ate the nested element the headline was about to animate.
- Line grouping by `offsetTop`, which measures against the nearest *positioned* ancestor — one `position:relative` wrapper reported `0` and invented a phantom line.
- A scramble effect that counted timer ticks rather than elapsed time, stretching a 0.9s effect into six seconds of noise whenever the main thread was busy.
- Entrance content that stayed permanently invisible if the runtime failed to load. There is a failsafe now, verified by blocking the module.
- A drag slider whose clip was bound to a class the markup never carried.
- A page reported as "slow" that turned out to be a shader running on a software-rendered GPU fallback — now detected and skipped automatically, the same way missing WebGL already was.
- A pinned three-beat section that, under reduced motion, rendered all three beats fully opaque on top of each other — unreadable — because nothing was hiding the other two outside the animation that reduced motion turns off.

</details>

<br>

## Requirements

Node 18+ and Claude Code. Run `npx playwright install chromium` once if you want the visual check.

<br>

## Licence

MIT — see [LICENSE](LICENSE). Use it, fork it, ship client work with it.

---

**Built by [Ansh Kalra / DRAG](https://github.com/ansh2807).** Explore the [project collection](https://github.com/ansh2807#selected-work).

<sub>[View the still cover](assets/brand/cover.png) · [Artwork source](https://github.com/ansh2807/ansh2807/blob/main/tools/generate_brand.py)</sub>
