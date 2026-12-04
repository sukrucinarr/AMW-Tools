# Architecture diagrams

Five compact block diagrams sharing one light palette. English text, opaque
white background, no repository name inside the images. 1672px wide, 16-colour
indexed PNG, ~40 KB each.

Each one is embedded where it is explained, so this file is an index rather than
a gallery — it does not repeat them.

| # | Diagram | Embedded in |
| --- | --- | --- |
| 1 | [System architecture](01-system-architecture.png) | [README](../../README.md#how-it-works) |
| 2 | [Request flow](02-request-flow.png) | [architecture.md](../architecture.md#the-request-path) |
| 3 | [Encode once, ask many](03-encode-once-ask-many.png) | [README](../../README.md#how-it-works) |
| 4 | [Logits to typed answers](04-logits-to-typed-answers.png) | [architecture.md](../architecture.md#why-it-is-fast) |
| 5 | [Calibration & reliability](05-calibration-and-reliability.png) | [architecture.md](../architecture.md#why-it-is-fast) |

| Colour | Role |
| --- | --- |
| Light blue | Inputs and document cache |
| Light purple | Processing and local model |
| Light green | Results |
| Light yellow | Validation, calibration and diagnostics |

## What the diagrams assert

Each of these is a property of the code, not an illustration:

- The document cache is shared only within one request. Questions run
  sequentially, and the cache is rewound *and verified* after every answer, so
  no question can see another.
- The engine reads final-position probabilities and builds typed JSON in code.
  No answer text is generated.
- `raw_mass` is read before any correction, which is why it measures
  answer-format coverage rather than whether the answer is right.
- Calibration is the identity unless a `calibration.json` fitted for the same
  model is present.
- `P + Q × S` counts processed tokens for equal-size question suffixes. It is
  not a runtime claim; measured timings are in
  [architecture.md](../architecture.md#why-it-is-fast).

## Regenerating

[prompts.md](prompts.md) has the generation prompts, and the rule that the
header carries only the diagram title and page number — never the project name,
so a rename never strands the images.

The generator emits 24-bit PNGs of about 1 MB each, carrying ~56,000 distinct
colours where the design uses twelve. Snapping each image to the palette above
by nearest neighbour in RGB and saving as a 16-colour indexed PNG takes the set
from 4.9 MB to 244 KB (96% smaller) at a mean per-channel error of 2.2–2.8 of
255 — visually identical, and slightly crisper, since the halo around the text
is part of what goes. Re-run that snap after regenerating anything, or the set
drifts back to being 20× the size of the code.
