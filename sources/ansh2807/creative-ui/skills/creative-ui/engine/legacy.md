# Locomotive Scroll

<https://scroll.locomotive.ca> — the library that made `data-scroll-speed`
parallax the default agency-site look. Two very different major versions are in
the wild, and knowing which one you are looking at is most of the work.

**Decision:** for a new project, use [Lenis](smooth.md). Locomotive v5 is itself
built on Lenis, so starting on Locomotive adds an abstraction layer without
adding capability. Use Locomotive when you are **inheriting** a codebase that
already has `data-scroll` attributes — porting them off is a rewrite nobody
asked for.

## Identify the version first

```bash
grep -o '"locomotive-scroll": *"[^"]*"' package.json
grep -rl "data-scroll-container\|scrollerProxy" . --include=*.{js,ts,jsx,tsx,html}
```

- `data-scroll-container` present, version `^4` -> **v4**. Virtual scroll: it
  transforms a wrapper element and the native scrollbar is fake.
- version `^5`, no container attribute -> **v5**. Native scroll position,
  Lenis under the hood, `data-scroll` attributes preserved.

## v5 (current)

```bash
npm i locomotive-scroll
```

```js
import LocomotiveScroll from "locomotive-scroll";

const locomotiveScroll = new LocomotiveScroll({
  lenisOptions: { lerp: 0.1, wheelMultiplier: 1 },
});
```

That is the whole setup. It scrolls the document natively, so `position: sticky`,
`position: fixed`, anchor links, and ScrollTrigger all behave normally — no
`scrollerProxy` needed.

Markup stays declarative:

```html
<section data-scroll-section>
  <img data-scroll data-scroll-speed="0.3" src="hero.webp" alt="" />
  <h2 data-scroll data-scroll-class="is-in" data-scroll-repeat>Heading</h2>
</section>
```

- `data-scroll` — track this element.
- `data-scroll-speed="0.3"` — parallax factor. **v5 speeds are on a different
  scale than v4** (v4 used values like `-3`); re-tune every value when upgrading
  rather than copying them across.
- `data-scroll-class="is-in"` — class added when in view. Pair with a CSS
  transition and you get reveals with no JS per element.
- `data-scroll-repeat` — re-trigger on re-entry.
- `data-scroll-offset="20%,10%"` — enter/leave offsets.

Access the underlying Lenis for anything the wrapper does not expose:

```js
locomotiveScroll.lenisInstance.scrollTo("#contact", { offset: -80 });
locomotiveScroll.lenisInstance.stop();
```

## v4 (legacy — only when inherited)

v4 moves a transformed container instead of scrolling the document. Every
consequence follows from that: `position: fixed` breaks, `sticky` breaks, and
ScrollTrigger has to be told where scroll actually lives.

```html
<div data-scroll-container>
  <section data-scroll-section>...</section>
</div>
```

```js
const scroller = document.querySelector("[data-scroll-container]");
const loco = new LocomotiveScroll({ el: scroller, smooth: true });

loco.on("scroll", ScrollTrigger.update);

ScrollTrigger.scrollerProxy(scroller, {
  scrollTop(value) {
    return arguments.length
      ? loco.scrollTo(value, { duration: 0, disableLerp: true })
      : loco.scroll.instance.scroll.y;
  },
  getBoundingClientRect() {
    return { top: 0, left: 0, width: innerWidth, height: innerHeight };
  },
  pinType: scroller.style.transform ? "transform" : "fixed",
});

ScrollTrigger.addEventListener("refresh", () => loco.update());
ScrollTrigger.refresh();

// every trigger must name the scroller:
gsap.to(el, { y: 100, scrollTrigger: { trigger: el, scroller, scrub: true } });
```

Forgetting `scroller:` on a single trigger is the classic v4 bug — that one
animation silently listens to `window` and never fires.

v4 rules to remember: call `loco.update()` after any DOM/height change; images
need explicit dimensions; and anything `position: fixed` must live **outside**
`[data-scroll-container]`.

## Upgrading v4 to v5

Only if the user asks. The path: delete `data-scroll-container` and
`data-scroll-section` wrappers, delete the whole `scrollerProxy` block, drop
`scroller:` from every ScrollTrigger, re-tune every `data-scroll-speed`, and
re-test every `fixed`/`sticky` element (most of the workarounds are now
unnecessary and actively wrong).

Docs: <https://scroll.locomotive.ca> ·
<https://github.com/locomotivemtl/locomotive-scroll>
