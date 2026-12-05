# Section skeletons

A named library of structural layouts, independent of content and independent
of motion. [devices.md](devices.md) answers "what does this section *do* when
you scroll it"; this answers "what is its shape." Both rules say the same
thing from different angles: adjacent sections must not repeat, and a page
where every section is a centered `max-w-6xl` stack is a template regardless
of what device or copy fills it.

The ten below are not invented — they are named after the fact, catalogued
from this skill's own reference build, which already rotates through all ten
across one page without repeating a shape back to back. Naming them turns
"don't repeat the skeleton" from a rule you have to remember into a list you
can check against: pick the next section's shape, confirm it differs from the
one before it, move on.

## The ten

**1. Centered statement** — headline and subhead centered on the page, wide
gutters, minimal supporting content, generous vertical space above and below.
The quietest shape on the list; spend it on the open and the close, where a
page benefits from stillness. Two uses on one page is normal (hero, final
CTA); a third reads as running out of ideas.

**2. Split editorial** — asymmetric two columns: eyebrow, headline, and lead
copy on one side (roughly 40%), supporting content on the other (60%),
neither centered. The workhorse for a "here's the problem" or "here's the
approach" section. Offset the split — 40/60 or 55/45, never a rigid 50/50,
which reads as a template grid rather than an editorial choice.

**3. Dense grid** — an N-up grid of equal-weight cells, gapless, hairline
borders between rather than gaps. Correct for anything genuinely plural and
comparable: capabilities, features, a component catalogue. Must fill the grid
completely — an odd count in a fixed-column grid leaves an orphan cell, which
is a worse failure than picking a different N. See [taste.md](taste.md).

**4. Horizontal rail** — vertical scroll becomes lateral travel, panels laid
out in a row. Meaningful for a genuine sequence or collection (a portfolio,
a tool list, a timeline); meaningless for three unrelated feature blurbs that
would be just as legible stacked. Needs a real mobile answer — collapse to a
vertical stack or a native swipe, never keep a pinned rail at 390px. See
[devices.md](devices.md).

**5. Comparison split** — two states of one piece of content shown at once,
side by side or interactively divided (a before/after, a draggable slider).
The strongest shape for making an argument rather than a claim: it lets the
visitor verify the difference themselves rather than trusting your adjective.
Both halves must be structurally identical — same skeleton, same content
slots — or the comparison is secretly about layout, not about the decision
being illustrated.

**6. Stat band** — a row of large numbers with small labels beneath, thin on
prose. Correct as a closing beat inside a longer section (proof after an
argument), wrong as a whole section on its own — a stat band with nothing
around it is a claim with no context. Numbers must be counted, not chosen for
effect; see the "don't round up" discipline in [verify.md](verify.md).

**7. Proof block** — a literal terminal or log-style panel (monospace,
dark, real or realistic output) paired with prose that explains what it is
proving. The shape for "don't take my word for it" — a build log, a test
run, a diff. Loses its power fast if used more than once on a page; it reads
as a device the second time, not evidence.

**8. Rule stack** — vertically stacked rows, each a number, a short title, and
one to two lines of body copy, separated by hairlines rather than cards. The
shape for an enumerated list that is genuinely sequential or ranked (rules,
steps, a changelog) — where a grid would falsely imply the items are
interchangeable and unordered.

**9. Full-bleed media band** — edge-to-edge image, video, or canvas with
minimal or no text overlaid, or a short caption set below rather than on top
of it. The shape that gives a page room to breathe visually between two
copy-dense sections; do not caption it into a de facto split-editorial
section, or it stops doing that job.

**10. Marquee band** — a thin, full-width strip, not a full section: a single
line of looping or scrolling content between two real sections. Reads as a
transition or a palate-cleanser, not as content in its own right — keep it
under one line of type and never put anything load-bearing inside it, since
anything meaningful there is skipped by anyone scrolling past a thin strip.

## Using the list

Sketch the scroll score before writing markup — one line per section, the
skeleton name plus the device name from devices.md — the same discipline
[devices.md](devices.md) already asks for on the motion side:

```
01 hero        centered statement    + kinetic type
02 problem     split editorial       + ground shift
03 compare     comparison split      + drag
04 proof       proof block           + typewriter
05 features    dense grid            + pointer glow
...
```

If two adjacent lines share a skeleton name, change one. A page under six
sections rarely needs more than four or five distinct skeletons; a page over
ten sections should be pulling from most of the list, not leaning on two.
