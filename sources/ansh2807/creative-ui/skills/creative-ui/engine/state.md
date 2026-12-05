# Motion (motion.dev)

The library formerly published as Framer Motion. Two entry points from one
package: a vanilla JS API and a React API.

```bash
npm i motion
```

```js
import { animate, scroll, inView, stagger, spring } from "motion";   // vanilla
```

```jsx
import { motion, AnimatePresence, useScroll, useTransform } from "motion/react"; // React
```

The older `framer-motion` package still resolves, but `motion/react` is the
current import path — use it in new code.

## When Motion instead of GSAP

Motion wins when the animation is a **function of component state**, and when
the thing being animated is a React tree.

| Use Motion for | Use [GSAP](timeline.md) for |
|---|---|
| Enter/exit of mounted components (`AnimatePresence`) | Scroll-pinned, scrubbed sequences |
| Layout animation — element changes size/position/parent | Long authored timelines with labels and overlaps |
| Shared-element transitions (`layoutId`) | SVG path drawing / morphing |
| Drag, hover, tap, focus gestures | Text splitting into lines/words/chars |
| Springs driven by React state | Anything vanilla or non-React |

They coexist fine in one project along that line. What is not fine is two
libraries animating the same element.

## React essentials

```jsx
<motion.div
  initial={{ opacity: 0, y: 16 }}
  animate={{ opacity: 1, y: 0 }}
  exit={{ opacity: 0, y: -8 }}
  transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
/>
```

`ease` as a cubic-bezier array is the honest way to keep motion on the token
scale; `[0.22, 1, 0.36, 1]` is a good out-expo-ish default.

### Springs

```jsx
transition={{ type: "spring", stiffness: 300, damping: 30, mass: 1 }}
// or the perceptual API — prefer this, it is far easier to tune:
transition={{ type: "spring", visualDuration: 0.4, bounce: 0.2 }}
```

Springs for anything the user physically moved (drag, toggle, gesture release).
Duration-based easing for anything the system initiated. Mixing them at random
is why some pages feel inconsistent without an obvious cause.

### Variants — the reason to use Motion at all

Parent state cascades to children, so a whole section orchestrates from one
prop instead of N delays.

```jsx
const list = {
  hidden: {},
  show: { transition: { staggerChildren: 0.06, delayChildren: 0.1 } },
};
const item = {
  hidden: { opacity: 0, y: 20 },
  show: { opacity: 1, y: 0, transition: { duration: 0.5, ease: [0.22, 1, 0.36, 1] } },
};

<motion.ul variants={list} initial="hidden" whileInView="show"
           viewport={{ once: true, amount: 0.3 }}>
  {items.map((i) => <motion.li key={i.id} variants={item}>{i.label}</motion.li>)}
</motion.ul>
```

`viewport={{ once: true }}` is almost always what you want — an element that
re-animates every time it re-enters reads as broken, not delightful.

### Exit animations

```jsx
<AnimatePresence mode="wait" initial={false}>
  {open && <motion.div key="panel" initial={{opacity:0}} animate={{opacity:1}} exit={{opacity:0}} />}
</AnimatePresence>
```

`mode="wait"` for route/tab swaps (old leaves fully before new enters).
`mode="popLayout"` when remaining items should reflow while one exits.
`initial={false}` suppresses the mount animation on first paint — use it for
anything above the fold.

A stable `key` is mandatory. Missing keys is the reason exit "does nothing".

### Layout animation

```jsx
<motion.div layout transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }} />
```

Motion measures before and after, then animates the delta with transforms — no
layout thrash. Use `layout="position"` when only position should animate and
size should snap. Add `layout` to children too, or they stretch.

Shared element across two components:

```jsx
{!open && <motion.img layoutId="cover" ... />}
{open  && <motion.img layoutId="cover" ... />}
```

Same `layoutId`, one mounted at a time. This is the cleanest thumbnail-to-detail
transition in React; GSAP's Flip is the vanilla equivalent.

### Scroll

```jsx
const ref = useRef(null);
const { scrollYProgress } = useScroll({
  target: ref,
  offset: ["start end", "end start"],   // 0 when top hits bottom of viewport
});
const y = useTransform(scrollYProgress, [0, 1], ["0%", "-30%"]);
const smoothY = useSpring(y, { stiffness: 120, damping: 20 });

<motion.div ref={ref} style={{ y: smoothY }} />
```

Motion's scroll hooks are good for parallax and progress bars. They are **not**
a substitute for ScrollTrigger's pinning, snapping, and refresh handling — if
the section needs to pin, use GSAP.

### Gestures

```jsx
<motion.button whileHover={{ scale: 1.03 }} whileTap={{ scale: 0.97 }}
               whileFocus={{ scale: 1.03 }} />
<motion.div drag dragConstraints={ref} dragElastic={0.15}
            dragTransition={{ bounceStiffness: 400, bounceDamping: 30 }} />
```

Always pair `whileHover` with `whileFocus`, or keyboard users get a dead
interface.

## Reduced motion

```jsx
import { MotionConfig } from "motion/react";
<MotionConfig reducedMotion="user">{children}</MotionConfig>
```

One wrapper at the root. Motion then disables transform/layout animation while
keeping opacity — the correct behaviour. For custom branches:

```jsx
const shouldReduce = useReducedMotion();
```

## Vanilla API

```js
import { animate, scroll, inView, stagger } from "motion";

animate(".card", { opacity: [0, 1], y: [20, 0] },
        { duration: 0.5, delay: stagger(0.06), ease: [0.22, 1, 0.36, 1] });

inView(".section", (el) => {
  animate(el, { opacity: 1 }, { duration: 0.6 });
  return () => {};          // optional leave callback
}, { amount: 0.3 });

// scroll-linked, hardware accelerated where possible
scroll(animate(".bar", { scaleX: [0, 1] }, { ease: "linear" }));
scroll(animate(".hero img", { y: [0, -120] }),
       { target: document.querySelector(".hero"), offset: ["start end", "end start"] });
```

The vanilla API is a genuinely good, tiny alternative to GSAP for
non-scroll-pinned work. It does not do pinning, timelines with labels, or text
splitting.

## Next.js

`motion/react` components need `"use client"`. Common pattern: a small client
wrapper that takes children, so server components stay server components.

## Failure modes

| Symptom | Cause |
|---|---|
| `exit` never runs | Component not inside `AnimatePresence`, or the key changed identity |
| Layout animation stretches text | Add `layout` to the child, or use `layout="position"` |
| Hero flashes then animates | Missing `initial={false}`, or SSR/client mismatch |
| Everything re-animates on scroll up | `viewport` missing `once: true` |
| Janky spring on a heavy element | Animating layout properties — animate `transform` instead |
| Works in dev, stutters in prod | Animating a non-composited property, or too many simultaneous layout animations |

Docs: <https://motion.dev/docs>
