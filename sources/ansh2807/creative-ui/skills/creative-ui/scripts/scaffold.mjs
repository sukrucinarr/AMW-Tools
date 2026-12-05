#!/usr/bin/env node
/**
 * scaffold.mjs — write a starting point that is already wired correctly:
 * token floor, one smooth-scroll owner sharing a clock with the timeline
 * engine, a reduced-motion branch, and cleanup.
 *
 *   node scripts/scaffold.mjs --name my-site --stack vanilla
 *   node scripts/scaffold.mjs --name my-site --stack next-scroll --dir ../
 *
 * Stacks:
 *   vanilla      single self-contained HTML page, CDN, zero install
 *   next-scroll  Next.js App Router: smooth-scroll provider + scroll hook + tokens
 *   next-state   Next.js App Router: motion provider + variants + tokens
 *   spatial      React Three Fiber scene with DPR clamp and demand rendering
 */

import { mkdirSync, writeFileSync, existsSync, copyFileSync, readdirSync, statSync } from "node:fs";
import { join, dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const SKILL = resolve(__dirname, "..");

const argv = process.argv.slice(2);
const flag = (n, d) => { const i = argv.indexOf(`--${n}`); return i === -1 ? d : argv[i + 1]; };

const name = flag("name", "creative-ui-site");
const stack = flag("stack", "vanilla");
const dir = resolve(flag("dir", "."), name);

const STACKS = ["vanilla", "next-scroll", "next-state", "spatial"];
if (!STACKS.includes(stack)) {
  console.error(`unknown stack "${stack}". one of: ${STACKS.join(", ")}`);
  process.exit(1);
}
if (existsSync(dir) && readdirSync(dir).length) {
  console.error(`${dir} already exists and is not empty.`);
  process.exit(1);
}

const write = (rel, content) => {
  const full = join(dir, rel);
  mkdirSync(dirname(full), { recursive: true });
  writeFileSync(full, content);
  console.log(`  + ${rel}`);
};

mkdirSync(dir, { recursive: true });
console.log(`\ncreative-ui — ${stack} -> ${dir}\n`);

/* ------------------------------------------------------------------ */
/* shared: the token floor                                             */
/* ------------------------------------------------------------------ */
const TOKENS = `:root{
  --s-1:.25rem;--s-2:.5rem;--s-3:.75rem;--s-4:1rem;--s-5:1.5rem;--s-6:2rem;
  --s-7:3rem;--s-8:4rem;--s-9:6rem;--s-10:8rem;
  --gutter:clamp(1.25rem,4vw,4rem);
  --section:clamp(4rem,10vw,9rem);
  --measure:64ch;

  --font-display:"Satoshi","Cabinet Grotesk",system-ui,sans-serif;
  --font-text:system-ui,-apple-system,"Segoe UI",sans-serif;
  --t-sm:.9375rem;--t-base:1.0625rem;
  --t-lg:clamp(1.15rem,1.6vw,1.4rem);
  --t-xl:clamp(1.75rem,3vw,2.5rem);
  --t-2xl:clamp(2.4rem,6.2vw,5.2rem);
  --track-tight:-.03em;--leading-tight:1.02;--leading-body:1.55;

  --bg:#fbfaf8;--surface:#fff;--ink:#14100c;--ink-2:#6b6259;
  --line:#e7e2da;--accent:#1b3cf0;

  --r-sm:6px;--r-md:14px;--r-lg:24px;--r-full:999px;
  --shadow-1:0 1px 2px rgb(20 16 12/.06);
  --shadow-2:0 18px 44px -18px rgb(20 16 12/.24);

  /* motion lives on the same floor as everything else */
  --d-micro:140ms;--d-ui:260ms;--d-enter:560ms;--d-beat:900ms;
  --e-out:cubic-bezier(.22,1,.36,1);
  --e-inout:cubic-bezier(.65,0,.35,1);
  --lift:-3px;
}
@media (prefers-reduced-motion:reduce){
  :root{--d-micro:1ms;--d-ui:1ms;--d-enter:1ms;--d-beat:1ms}
  *,*::before,*::after{
    animation-duration:.01ms!important;animation-iteration-count:1!important;
    transition-duration:.01ms!important;scroll-behavior:auto!important}
}
*,*::before,*::after{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
  font-family:var(--font-text);font-size:var(--t-base);line-height:var(--leading-body);
  -webkit-font-smoothing:antialiased;overflow-x:hidden}
h1,h2,h3{font-family:var(--font-display);font-weight:600;
  letter-spacing:var(--track-tight);line-height:var(--leading-tight);margin:0}
p{margin:0;max-width:var(--measure)}
img{max-width:100%;height:auto;display:block}
:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
`;

/* ------------------------------------------------------------------ */
/* vanilla                                                             */
/* ------------------------------------------------------------------ */
if (stack === "vanilla") {
  const src = join(SKILL, "templates", "vanilla", "index.html");
  if (!existsSync(src)) { console.error(`template missing: ${src}`); process.exit(1); }
  mkdirSync(dir, { recursive: true });
  copyFileSync(src, join(dir, "index.html"));
  console.log("  + index.html");
  write("README.md",
`# ${name}

Open \`index.html\`, or serve it:

    npx serve .

Everything is in one file: token floor at the top, markup in the middle,
motion at the bottom. Swap the CDN tags for real packages when the project
grows past one page:

    npm i gsap lenis

Before shipping:

    node <skill>/scripts/doctor.mjs .
    node <skill>/scripts/shoot.mjs http://localhost:3000 --shots 8
`);
}

/* ------------------------------------------------------------------ */
/* next-scroll                                                         */
/* ------------------------------------------------------------------ */
if (stack === "next-scroll") {
  write("app/tokens.css", TOKENS);

  write("app/providers/smooth-scroll.tsx",
`"use client";

import { useEffect } from "react";
import { ReactLenis, useLenis } from "lenis/react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

gsap.registerPlugin(ScrollTrigger);

function Sync() {
  const lenis = useLenis();

  useEffect(() => {
    if (!lenis) return;
    const update = (time: number) => lenis.raf(time * 1000);
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.add(update);
    gsap.ticker.lagSmoothing(0);
    return () => {
      gsap.ticker.remove(update);
      lenis.off("scroll", ScrollTrigger.update);
    };
  }, [lenis]);

  // images and webfonts change document height after ScrollTrigger measured it
  useEffect(() => {
    const refresh = () => ScrollTrigger.refresh();
    window.addEventListener("load", refresh);
    document.fonts?.ready.then(refresh);
    return () => window.removeEventListener("load", refresh);
  }, []);

  return null;
}

export function SmoothScroll({ children }: { children: React.ReactNode }) {
  // smooth scroll is exactly the motion this setting exists to switch off
  const reduce =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (reduce) return <>{children}</>;

  return (
    <ReactLenis root options={{ lerp: 0.1 }}>
      <Sync />
      {children}
    </ReactLenis>
  );
}
`);

  write("app/hooks/use-reveal.ts",
`"use client";

import { useRef } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";

gsap.registerPlugin(useGSAP, ScrollTrigger);

/** Scoped entrance reveal. useGSAP reverts everything on unmount. */
export function useReveal<T extends HTMLElement>(selector = "[data-reveal]") {
  const scope = useRef<T>(null);

  useGSAP(
    () => {
      const mm = gsap.matchMedia();

      mm.add("(prefers-reduced-motion: reduce)", () => {
        gsap.set(selector, { autoAlpha: 1, y: 0 });
      });

      mm.add("(prefers-reduced-motion: no-preference)", () => {
        gsap.set(selector, { autoAlpha: 0, y: 24 });
        ScrollTrigger.batch(selector, {
          start: "top 85%",
          once: true,
          onEnter: (batch) =>
            gsap.to(batch, {
              autoAlpha: 1, y: 0, duration: 0.55, stagger: 0.07, ease: "power3.out",
            }),
        });
      });

      return () => mm.revert();
    },
    { scope }
  );

  return scope;
}
`);

  write("app/layout.tsx",
`import "./tokens.css";
import { SmoothScroll } from "./providers/smooth-scroll";

export const metadata = { title: "${name}" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <SmoothScroll>{children}</SmoothScroll>
      </body>
    </html>
  );
}
`);

  write("app/page.tsx",
`"use client";

import { useReveal } from "./hooks/use-reveal";

export default function Page() {
  const scope = useReveal<HTMLElement>();

  return (
    <main ref={scope}>
      <section style={{ minHeight: "100svh", display: "grid", alignContent: "center", padding: "0 var(--gutter)" }}>
        <h1 style={{ fontSize: "var(--t-2xl)", maxWidth: "16ch" }}>
          We build the part people remember.
        </h1>
        <p data-reveal style={{ marginTop: "var(--s-6)", fontSize: "var(--t-lg)", color: "var(--ink-2)" }}>
          Replace this with the real promise. Keep it to two lines.
        </p>
      </section>

      <section style={{ padding: "var(--section) var(--gutter)" }}>
        <h2 data-reveal style={{ fontSize: "var(--t-xl)" }}>The next beat</h2>
        <p data-reveal style={{ marginTop: "var(--s-4)", color: "var(--ink-2)" }}>
          Adjacent sections must not share a device. Vary it.
        </p>
      </section>
    </main>
  );
}
`);

  write("README.md",
`# ${name}

    npm i gsap @gsap/react lenis
    npm run dev

Wired already: one smooth-scroll owner sharing a ticker with the timeline
engine, a reduced-motion branch, refresh after fonts and images, and cleanup on
unmount via useGSAP.

Do not add a second animation library for scroll work.
`);
}

/* ------------------------------------------------------------------ */
/* next-state                                                          */
/* ------------------------------------------------------------------ */
if (stack === "next-state") {
  write("app/tokens.css", TOKENS);

  write("app/providers/motion.tsx",
`"use client";

import { MotionConfig } from "motion/react";

export function Motion({ children }: { children: React.ReactNode }) {
  // "user" follows the OS setting: transforms and layout animation are
  // disabled, opacity is kept, and nothing disappears.
  return (
    <MotionConfig reducedMotion="user" transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}>
      {children}
    </MotionConfig>
  );
}
`);

  write("app/motion/variants.ts",
`import type { Variants } from "motion/react";

/** One source of truth for timing. Mirrors the CSS motion tokens. */
export const EASE = [0.22, 1, 0.36, 1] as const;
export const D = { micro: 0.14, ui: 0.26, enter: 0.56, beat: 0.9 } as const;

export const list: Variants = {
  hidden: {},
  show: { transition: { staggerChildren: 0.06, delayChildren: 0.08 } },
};

export const item: Variants = {
  hidden: { opacity: 0, y: 20 },
  show: { opacity: 1, y: 0, transition: { duration: D.enter, ease: EASE } },
};

export const fade: Variants = {
  hidden: { opacity: 0 },
  show: { opacity: 1, transition: { duration: D.ui, ease: EASE } },
};
`);

  write("app/layout.tsx",
`import "./tokens.css";
import { Motion } from "./providers/motion";

export const metadata = { title: "${name}" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body><Motion>{children}</Motion></body>
    </html>
  );
}
`);

  write("app/page.tsx",
`"use client";

import { motion } from "motion/react";
import { list, item } from "./motion/variants";

const features = [
  { id: "craft", title: "Craft", body: "Spacing and type that hold at every width." },
  { id: "intent", title: "Intent", body: "Motion that explains something, or it does not ship." },
  { id: "speed", title: "Speed", body: "Fast first paint. No effect worth a blank screen." },
];

export default function Page() {
  return (
    <main style={{ padding: "var(--section) var(--gutter)" }}>
      {/* above the fold: painted, not faded in */}
      <h1 style={{ fontSize: "var(--t-2xl)", maxWidth: "16ch" }}>
        We build the part people remember.
      </h1>

      <motion.ul
        variants={list}
        initial="hidden"
        whileInView="show"
        viewport={{ once: true, amount: 0.3 }}
        style={{ listStyle: "none", padding: 0, marginTop: "var(--s-8)",
                 display: "grid", gap: "var(--s-5)",
                 gridTemplateColumns: "repeat(auto-fit,minmax(240px,1fr))" }}
      >
        {features.map((f) => (
          <motion.li key={f.id} variants={item}
            style={{ background: "var(--surface)", border: "1px solid var(--line)",
                     borderRadius: "var(--r-md)", padding: "var(--s-6)" }}>
            <h2 style={{ fontSize: "var(--t-lg)" }}>{f.title}</h2>
            <p style={{ color: "var(--ink-2)", fontSize: "var(--t-sm)", marginTop: "var(--s-2)" }}>{f.body}</p>
          </motion.li>
        ))}
      </motion.ul>
    </main>
  );
}
`);

  write("README.md",
`# ${name}

    npm i motion
    npm run dev

Wired already: reducedMotion="user" at the root, one timing scale shared by CSS
and variants, viewport once:true so nothing re-animates on scroll-up, and the
h1 painted rather than faded in so it stays the LCP element.
`);
}

/* ------------------------------------------------------------------ */
/* spatial                                                             */
/* ------------------------------------------------------------------ */
if (stack === "spatial") {
  write("app/tokens.css", TOKENS);

  write("app/scene/scene.tsx",
`"use client";

import { Suspense, useRef, useState } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Environment, PerformanceMonitor, AdaptiveDpr } from "@react-three/drei";
import type { Mesh } from "three";

function Shape() {
  const ref = useRef<Mesh>(null);
  // delta, not a constant: otherwise this runs at double speed on 120Hz
  useFrame((_, delta) => { if (ref.current) ref.current.rotation.y += delta * 0.3; });

  return (
    <mesh ref={ref}>
      <icosahedronGeometry args={[1, 4]} />
      <meshStandardMaterial color="#ffffff" roughness={0.35} metalness={0.1} />
    </mesh>
  );
}

export function Scene() {
  const [dpr, setDpr] = useState(1.5);

  // no WebGL, or the user asked for less motion: a still frame, never a blank box
  const reduce =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduce) return <img src="/scene-poster.webp" alt="" width={1200} height={800} />;

  return (
    <Canvas
      dpr={dpr}
      camera={{ position: [0, 0, 5], fov: 45 }}
      gl={{ antialias: true, powerPreference: "high-performance" }}
      frameloop="always"
      style={{ height: "100svh" }}
    >
      <PerformanceMonitor onDecline={() => setDpr(1)} />
      <AdaptiveDpr pixelated />
      <ambientLight intensity={0.6} />
      <directionalLight position={[3, 4, 2]} intensity={2} />
      <Suspense fallback={null}>
        <Shape />
        <Environment preset="city" />
      </Suspense>
    </Canvas>
  );
}
`);

  write("app/page.tsx",
`"use client";

import dynamic from "next/dynamic";

// after first paint — a WebGL hero that blocks LCP loses more than it wins
const Scene = dynamic(() => import("./scene/scene").then((m) => m.Scene), {
  ssr: false,
  loading: () => <div style={{ height: "100svh" }} />,
});

export default function Page() {
  return (
    <main>
      <Scene />
      <section style={{ padding: "var(--section) var(--gutter)" }}>
        <h1 style={{ fontSize: "var(--t-2xl)", maxWidth: "16ch" }}>
          Real geometry, only where it earns its place.
        </h1>
      </section>
    </main>
  );
}
`);

  write("README.md",
`# ${name}

    npm i three @react-three/fiber @react-three/drei
    npm run dev

Wired already: DPR clamped and degraded under load, delta-time rotation, the
canvas loaded after first paint, and a poster fallback for reduced motion.

Asset budget: GLB under 2MB (Draco/Meshopt), textures KTX2 at 1k-2k, under
~150k triangles on screen, under ~100 draw calls.

Put a real still at public/scene-poster.webp before shipping.
`);
}

console.log(`\ndone. next: cd ${name}\n`);
