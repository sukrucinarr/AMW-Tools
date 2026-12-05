# Three.js / React Three Fiber

Real 3D. Reach for it only when the thing on screen genuinely needs geometry,
material response to light, or depth that survives being orbited.

**Do not use Three.js for:** a rotating logo (CSS 3D transform), a parallax
stack (transforms), a gradient that moves (CSS or a shader on a single quad), a
product spin (an image sequence scrubbed by scroll is smaller, sharper, and
works everywhere). A 600kb bundle for a shape a `<div>` could fake is the most
expensive mistake in this repo.

```bash
npm i three
npm i three @react-three/fiber @react-three/drei    # React
```

## Vanilla skeleton that is actually correct

```js
import * as THREE from "three";

const canvas = document.querySelector("#scene");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));   // clamp DPR
renderer.setSize(innerWidth, innerHeight, false);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.0;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, innerWidth / innerHeight, 0.1, 100);
camera.position.set(0, 0, 5);

scene.add(new THREE.AmbientLight(0xffffff, 0.6));
const key = new THREE.DirectionalLight(0xffffff, 2);
key.position.set(3, 4, 2);
scene.add(key);

const mesh = new THREE.Mesh(
  new THREE.IcosahedronGeometry(1, 4),
  new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.35, metalness: 0.1 })
);
scene.add(mesh);

const clock = new THREE.Clock();
let raf;
function tick() {
  const dt = clock.getDelta();          // frame-rate independent
  mesh.rotation.y += dt * 0.4;
  renderer.render(scene, camera);
  raf = requestAnimationFrame(tick);
}
tick();

const onResize = () => {
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(innerWidth, innerHeight, false);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
};
addEventListener("resize", onResize);

// teardown — mandatory in any SPA
function destroy() {
  cancelAnimationFrame(raf);
  removeEventListener("resize", onResize);
  scene.traverse((o) => {
    if (o.geometry) o.geometry.dispose();
    if (o.material) [].concat(o.material).forEach((m) => {
      Object.values(m).forEach((v) => v?.isTexture && v.dispose());
      m.dispose();
    });
  });
  renderer.dispose();
}
```

Four things in there are the difference between a demo and a shippable scene:
**DPR clamp** (a 3x phone renders 9x the pixels), **delta time** (otherwise the
scene runs at double speed on a 120Hz display), **resize handling**, and
**disposal** (WebGL contexts and GPU memory are not garbage collected).

## Pause when off-screen

A hero canvas that keeps rendering while the user reads the footer is burning
battery for nothing.

```js
const io = new IntersectionObserver(([e]) => {
  e.isIntersecting ? tick() : cancelAnimationFrame(raf);
});
io.observe(canvas);
```

Also pause on `document.hidden` via `visibilitychange`.

## React Three Fiber

```jsx
"use client";
import { Canvas, useFrame } from "@react-three/fiber";
import { Environment, useGLTF, Float, PerformanceMonitor } from "@react-three/drei";

function Model(props) {
  const { scene } = useGLTF("/model.glb");
  const ref = useRef();
  useFrame((state, delta) => { ref.current.rotation.y += delta * 0.3; });
  return <primitive ref={ref} object={scene} {...props} />;
}

export default function Scene() {
  const [dpr, setDpr] = useState(1.5);
  return (
    <Canvas
      dpr={dpr}
      camera={{ position: [0, 0, 5], fov: 45 }}
      gl={{ antialias: true, powerPreference: "high-performance" }}
      frameloop="demand"           // render only when something changes
    >
      <PerformanceMonitor onDecline={() => setDpr(1)} />
      <ambientLight intensity={0.6} />
      <directionalLight position={[3, 4, 2]} intensity={2} />
      <Suspense fallback={null}>
        <Float speed={1.2} rotationIntensity={0.4}><Model /></Float>
        <Environment preset="city" />
      </Suspense>
    </Canvas>
  );
}
useGLTF.preload("/model.glb");
```

R3F disposes automatically on unmount, which removes most of the vanilla
teardown burden. `frameloop="demand"` is the single biggest win for a scene that
is not continuously animating — it renders on change instead of at 60fps.

`<PerformanceMonitor>` from drei is the honest way to degrade on weak hardware:
drop DPR first, then effects, then geometry detail.

Useful drei helpers: `OrbitControls`, `Environment`, `useGLTF`, `Html`,
`ScrollControls` + `useScroll`, `MeshTransmissionMaterial`, `Text`, `Instances`,
`Bvh`, `AdaptiveDpr`.

## Scroll-driven 3D

Two approaches, pick by who owns scroll:

1. **GSAP owns it** (preferred when the page already uses ScrollTrigger). Tween
   a plain object and read it in the render loop, or tween camera/mesh props
   directly with `ease: "none"` and `scrub: true`:

```js
gsap.to(camera.position, {
  z: 2, y: 1, ease: "none",
  scrollTrigger: { trigger: ".scene", start: "top top", end: "+=200%", scrub: true, pin: true },
});
```

2. **R3F owns it** — `<ScrollControls pages={3}>` + `useScroll()` inside
   `useFrame`. Self-contained, but it takes over scrolling for that region, so
   do not combine it with Lenis on the same axis.

## Asset budget

| Asset | Rule |
|---|---|
| GLB model | Draco or Meshopt compressed. Target < 2MB. `gltf-transform optimize in.glb out.glb` |
| Textures | KTX2 / Basis. Power-of-two. 1024 or 2048, not 4096 |
| Environment | Pre-filtered `.hdr` at 1k or a drei `preset` — never a raw 4k HDR |
| Polys | Under ~150k triangles on screen for a marketing page |
| Draw calls | Under ~100. Use `<Instances>` for repeats |

Load the scene **after** first paint. A WebGL hero that blocks LCP loses more
than the scene wins. Render a poster image, swap in the canvas on load, and
respect `navigator.connection?.saveData`.

## Reduced motion and no-WebGL

```js
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const ok = (() => { try { return !!document.createElement("canvas").getContext("webgl2"); }
                    catch { return false; } })();
if (reduce || !ok) { showPosterImage(); }
```

Under reduced motion, a static render of the scene at its best camera angle is
the correct fallback — not a blank box.

Docs: <https://threejs.org/docs/> · R3F: <https://r3f.docs.pmnd.rs> ·
drei: <https://drei.docs.pmnd.rs>
