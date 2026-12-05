/**
 * creative-ui / effects / webgl.js
 *
 * The GPU half of the effects runtime. Two things worth the bundle:
 *
 *   field(...)     a full-bleed shader ground that breathes, reacts to the
 *                  pointer, and reacts to scroll velocity. This is the layer
 *                  that separates a page that looks made from a page that
 *                  looks generated, and it costs one quad.
 *   distort(...)   images that warp under the pointer and under scroll speed.
 *
 * Both take a `three` module so the host page controls the import:
 *   import * as THREE from "three";
 *   import { field, distort } from "./webgl.js";
 *   const stop = field(THREE, { mount: document.querySelector(".hero") });
 *
 * Both: clamp DPR, pause off-screen and on hidden tabs, dispose everything on
 * destroy, and refuse to start under reduced motion or without WebGL — the
 * caller is expected to have a real rest state underneath.
 */

const REDUCE = typeof matchMedia !== "undefined" &&
  matchMedia("(prefers-reduced-motion: reduce)").matches;

/* Recognisable software rasterizers. When the renderer string matches one of
   these, the GPU path is unavailable and everything is running on the CPU
   instead — a full-screen fragment shader that would cost sub-millisecond
   time on real hardware can instead cost hundreds of milliseconds per frame,
   turning ordinary mouse movement into single-digit fps. This is not
   hypothetical: it reproduced on this exact machine (SwiftShader, no GPU
   passthrough) with real Playwright-driven mouse input, not synthetic events. */
const SOFTWARE_RENDERERS = /swiftshader|llvmpipe|software|microsoft basic render|d3d11 warp/i;

export function supported() {
  try {
    const c = document.createElement("canvas");
    const gl = c.getContext("webgl2") || c.getContext("webgl");
    if (!gl) return false;

    const dbg = gl.getExtension("WEBGL_debug_renderer_info");
    const renderer = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
    if (renderer && SOFTWARE_RENDERERS.test(String(renderer))) return false;

    return true;
  } catch { return false; }
}

const VERT = `
  varying vec2 vUv;
  void main(){ vUv = uv; gl_Position = vec4(position, 1.0); }
`;

/* Domain-warped fbm. Cheap, and it never repeats visibly. */
const FIELD_FRAG = `
  precision highp float;
  varying vec2 vUv;
  uniform float uTime, uAspect, uVelocity, uIntensity, uGrain, uClickAge;
  uniform vec2  uPointer, uClickPos;
  uniform vec3  uBg, uC1, uC2, uC3;

  vec2 hash(vec2 p){
    p = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)));
    return -1.0 + 2.0 * fract(sin(p) * 43758.5453123);
  }
  float noise(vec2 p){
    vec2 i = floor(p), f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(dot(hash(i + vec2(0.0,0.0)), f - vec2(0.0,0.0)),
                   dot(hash(i + vec2(1.0,0.0)), f - vec2(1.0,0.0)), u.x),
               mix(dot(hash(i + vec2(0.0,1.0)), f - vec2(0.0,1.0)),
                   dot(hash(i + vec2(1.0,1.0)), f - vec2(1.0,1.0)), u.x), u.y);
  }
  float fbm(vec2 p){
    float v = 0.0, a = 0.5;
    for(int i = 0; i < 5; i++){ v += a * noise(p); p *= 2.02; a *= 0.5; }
    return v;
  }

  void main(){
    vec2 uv = vUv;
    vec2 p  = vec2((uv.x - 0.5) * uAspect, uv.y - 0.5);

    float t = uTime * 0.06;

    // pointer pushes the field around, scroll velocity stretches it
    vec2 toP = p - vec2(uPointer.x * uAspect * 0.5, uPointer.y * 0.5);
    float pull = exp(-dot(toP, toP) * 3.2);
    p += toP * pull * 0.28;
    p.y *= 1.0 + uVelocity * 0.16;

    // two levels of domain warp
    vec2 q = vec2(fbm(p + vec2(0.0, t)), fbm(p + vec2(5.2, 1.3 - t)));
    vec2 r = vec2(fbm(p + 2.4 * q + vec2(1.7, 9.2) + 0.15 * t),
                  fbm(p + 2.4 * q + vec2(8.3, 2.8) - 0.12 * t));
    float f = fbm(p + 2.2 * r);

    float m1 = smoothstep(0.05, 0.85, f + 0.25 * length(r));
    float m2 = smoothstep(0.15, 0.95, dot(q, r) + 0.5);
    float m3 = smoothstep(0.20, 1.00, f * 1.4 + pull * 0.5);

    vec3 col = uBg;
    col = mix(col, uC1, m1 * uIntensity);
    col = mix(col, uC2, m2 * uIntensity * 0.85);
    col = mix(col, uC3, m3 * uIntensity * 0.65);

    // a click sends one expanding, fading ring through the field — the ground
    // answers a tap the way it already answers the pointer and the scroll
    vec2 cp = vec2(uClickPos.x * uAspect * 0.5, uClickPos.y * 0.5);
    float ringR = uClickAge * 1.7;
    float ring = smoothstep(0.05, 0.0, abs(length(p - cp) - ringR)) * exp(-uClickAge * 1.4);
    col = mix(col, uC3, ring * 0.9);

    // grain, or large flat gradients band on real displays
    float g = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453);
    col += (g - 0.5) * uGrain;

    gl_FragColor = vec4(col, 1.0);
  }
`;

function hexToVec3(THREE, hex) {
  const c = new THREE.Color(hex);
  return new THREE.Vector3(c.r, c.g, c.b);
}

/* Dust motes. Deliberately NOT a separate WebGL context — the perf pass on
   this page measured a second live context at a 25% frame-rate cost even
   gated off-screen. Particles ride in field()'s existing scene instead, share
   its uTime/uVelocity/uPointer uniforms by reference, and cost one extra draw
   call of ~100 vertices — immeasurable next to the fragment shader they sit
   on top of. If you want particles somewhere field() isn't mounted, that is
   the signal to add a second field() call, not a bespoke context. */
const PARTICLE_VERT = `
  uniform float uTime, uSize, uPixelRatio, uSpeed, uVelocity, uClickAge;
  uniform vec2 uPointer, uClickPos;
  attribute float aSeed, aScale;
  varying float vAlpha;

  void main(){
    vec3 pos = position;
    float t = uTime * uSpeed * (1.0 + abs(uVelocity) * 0.6);

    // ambient drift around a fixed base — no unbounded travel, nothing to wrap
    pos.x += sin(t * 0.6 + aSeed) * 0.05;
    pos.y += cos(t * 0.5 + aSeed * 1.3) * 0.05;

    // the same pointer the ground reacts to gently pushes the dust away
    vec2 toP = pos.xy - uPointer;
    float d = exp(-dot(toP, toP) * 4.0);
    pos.xy += normalize(toP + 1e-4) * d * 0.1;

    // a click scatters the motes nearest it, same ring the ground answers with
    vec2 toC = pos.xy - uClickPos;
    float burst = exp(-dot(toC, toC) * 3.0) * exp(-uClickAge * 2.2);
    pos.xy += normalize(toC + 1e-4) * burst * 0.5;

    vAlpha = 0.45 + 0.55 * sin(t * 1.6 + aSeed * 2.0);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(pos, 1.0);
    gl_PointSize = uSize * aScale * uPixelRatio;
  }
`;

const PARTICLE_FRAG = `
  precision highp float;
  uniform vec3 uColor;
  uniform float uOpacity;
  varying float vAlpha;

  void main(){
    vec2 uv = gl_PointCoord - 0.5;
    float d = length(uv);
    if (d > 0.5) discard;
    gl_FragColor = vec4(uColor, smoothstep(0.5, 0.0, d) * uOpacity * vAlpha);
  }
`;

function makeParticles(THREE, opts, shared) {
  const { count, size, color, opacity, speed, spread } = opts;
  const positions = new Float32Array(count * 3);
  const seeds = new Float32Array(count);
  const scales = new Float32Array(count);
  for (let i = 0; i < count; i++) {
    positions[i * 3]     = (Math.random() * 2 - 1) * spread.x;
    positions[i * 3 + 1] = (Math.random() * 2 - 1) * spread.y;
    positions[i * 3 + 2] = 0;
    seeds[i] = Math.random() * Math.PI * 2;
    scales[i] = 0.5 + Math.random();
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geo.setAttribute("aSeed", new THREE.BufferAttribute(seeds, 1));
  geo.setAttribute("aScale", new THREE.BufferAttribute(scales, 1));

  const uniforms = {
    uTime: shared.uTime, uVelocity: shared.uVelocity, uPointer: shared.uPointer,
    uClickPos: shared.uClickPos, uClickAge: shared.uClickAge,
    uSize: { value: size }, uSpeed: { value: speed },
    uColor: { value: hexToVec3(THREE, color) }, uOpacity: { value: opacity },
    uPixelRatio: { value: shared.dprCap() },
  };
  const mat = new THREE.ShaderMaterial({
    vertexShader: PARTICLE_VERT, fragmentShader: PARTICLE_FRAG, uniforms,
    transparent: true, depthTest: false, depthWrite: false,
  });
  return new THREE.Points(geo, mat);
}

/**
 * Full-bleed animated shader ground, with an optional dust-mote layer sharing
 * its context.
 * @returns {Function} destroy
 */
export function field(THREE, {
  mount = document.body,
  colors = ["#fbfaf8", "#c9d4ff", "#ffd9c7", "#1b3cf0"], // bg, c1, c2, c3
  intensity = 0.55,
  grain = 0.035,
  speed = 1,
  maxDpr = 1.75,
  fps = 30,
  pointer = true,
  velocitySource = null,   // () => number, e.g. a Lenis velocity
  particles = null,        // { count, size, color, opacity, speed, spread:{x,y} } | null
  ripple = false,          // a click sends one ring through the ground and its dust
} = {}) {
  if (REDUCE || !supported() || !THREE) return () => {};

  const canvas = document.createElement("canvas");
  canvas.className = "cu-field";
  canvas.setAttribute("aria-hidden", "true");
  Object.assign(canvas.style, {
    position: "absolute", inset: "0", width: "100%", height: "100%",
    display: "block", pointerEvents: "none",
  });
  mount.prepend(canvas);

  /* A narrow viewport is usually a phone: fewer pixels of GPU, and often no
     GPU at all behind a headless or low-power renderer. A full-bleed fragment
     shader at DPR 2 there starves the main thread — timers stretch, entrances
     stutter. Spend less on small screens. */
  const dprCap = () => Math.min(window.devicePixelRatio, window.innerWidth < 800 ? 1.25 : maxDpr);

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: false });
  renderer.setPixelRatio(dprCap());

  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

  const uniforms = {
    uTime:      { value: 0 },
    uAspect:    { value: 1 },
    uPointer:   { value: new THREE.Vector2(0, 0) },
    uVelocity:  { value: 0 },
    uIntensity: { value: intensity },
    uGrain:     { value: grain },
    // parked far outside the field so the ring/burst contribute nothing until
    // a real click sets a real position
    uClickPos:  { value: new THREE.Vector2(0, -999) },
    uClickAge:  { value: 999 },
    uBg: { value: hexToVec3(THREE, colors[0]) },
    uC1: { value: hexToVec3(THREE, colors[1]) },
    uC2: { value: hexToVec3(THREE, colors[2]) },
    uC3: { value: hexToVec3(THREE, colors[3]) },
  };

  const quad = new THREE.Mesh(
    new THREE.PlaneGeometry(2, 2),
    new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader: FIELD_FRAG, uniforms })
  );
  scene.add(quad);

  let dust = null;
  if (particles) {
    dust = makeParticles(THREE, {
      count: particles.count ?? 100,
      size: particles.size ?? 3,
      color: particles.color ?? colors[3],
      opacity: particles.opacity ?? 0.4,
      speed: particles.speed ?? 0.35,
      spread: particles.spread ?? { x: 1.5, y: 1.15 },
    }, { uTime: uniforms.uTime, uVelocity: uniforms.uVelocity, uPointer: uniforms.uPointer,
         uClickPos: uniforms.uClickPos, uClickAge: uniforms.uClickAge, dprCap });
    scene.add(dust);
  }

  /* Cache the mount's box instead of measuring it on every pointermove.
     getBoundingClientRect forces a synchronous layout read if anything has
     invalidated layout since the last one — reading it on literally every
     raw pointer event (which can fire well past 60/sec) is what turned a
     mouse wave across this page into single-digit fps. The box only moves on
     resize or scroll, so refreshing the cache there is enough. */
  let rect = mount.getBoundingClientRect();
  const resize = () => {
    const w = mount.clientWidth || window.innerWidth;
    const h = mount.clientHeight || window.innerHeight;
    renderer.setSize(w, h, false);
    renderer.setPixelRatio(dprCap());
    uniforms.uAspect.value = w / h;
    if (dust) dust.material.uniforms.uPixelRatio.value = dprCap();
    rect = mount.getBoundingClientRect();
  };
  resize();
  window.addEventListener("resize", resize);
  // scroll fires far more often than resize — batch the re-measure to one per frame
  let rectRaf = 0;
  const onScroll = () => {
    if (rectRaf) return;
    rectRaf = requestAnimationFrame(() => { rect = mount.getBoundingClientRect(); rectRaf = 0; });
  };
  window.addEventListener("scroll", onScroll, { passive: true });

  const target = { x: 0, y: 0 };
  const onMove = (e) => {
    target.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    target.y = -(((e.clientY - rect.top) / rect.height) * 2 - 1);
  };
  if (pointer) window.addEventListener("pointermove", onMove, { passive: true });

  /* one ring at a time, keyed off a timestamp rather than a manually
     incremented counter — no drift, and nothing to reset between clicks */
  let clickAt = -9999;
  const onDown = (e) => {
    const r = mount.getBoundingClientRect();
    uniforms.uClickPos.value.set(
      ((e.clientX - r.left) / r.width) * 2 - 1,
      -(((e.clientY - r.top) / r.height) * 2 - 1)
    );
    clickAt = performance.now();
  };
  if (ripple) mount.addEventListener("pointerdown", onDown, { passive: true });

  let raf = 0, last = performance.now(), running = false, vel = 0, lastDraw = 0;
  const minGap = 1000 / fps;

  /* Ambient motion does not need 60fps. Capping the decorative layers halves
     their render calls and gives the frame budget back to scrolling, which the
     visitor genuinely can perceive. */
  const tick = (now) => {
    raf = requestAnimationFrame(tick);
    if (now - lastDraw < minGap) return;
    const dt = Math.min((now - last) / 1000, 0.05);
    last = now;
    lastDraw = now;

    if (ripple) uniforms.uClickAge.value = (now - clickAt) / 1000;
    uniforms.uTime.value += dt * speed;
    // ease toward the pointer rather than snapping — the field has mass
    uniforms.uPointer.value.x += (target.x - uniforms.uPointer.value.x) * 0.045;
    uniforms.uPointer.value.y += (target.y - uniforms.uPointer.value.y) * 0.045;

    if (velocitySource) {
      const raw = Math.max(-3, Math.min(3, (velocitySource() || 0) / 900));
      vel += (raw - vel) * 0.08;
      uniforms.uVelocity.value = vel;
    }
    renderer.render(scene, camera);
  };

  const start = () => { if (running) return; running = true; last = performance.now(); raf = requestAnimationFrame(tick); };
  const stop  = () => { running = false; cancelAnimationFrame(raf); };

  /* threshold 0 starts rendering when a single pixel enters, so two grounds
     end up running at once through the middle of a scroll. */
  const io = new IntersectionObserver(([e]) => (e.isIntersecting ? start() : stop()), { threshold: 0.08 });
  io.observe(canvas);
  const onVis = () => (document.hidden ? stop() : start());
  document.addEventListener("visibilitychange", onVis);

  return function destroy() {
    stop();
    io.disconnect();
    document.removeEventListener("visibilitychange", onVis);
    window.removeEventListener("resize", resize);
    window.removeEventListener("scroll", onScroll);
    cancelAnimationFrame(rectRaf);
    if (pointer) window.removeEventListener("pointermove", onMove);
    if (ripple) mount.removeEventListener("pointerdown", onDown);
    quad.geometry.dispose();
    quad.material.dispose();
    if (dust) { dust.geometry.dispose(); dust.material.dispose(); }
    renderer.dispose();
    canvas.remove();
  };
}

/* ------------------------------------------------------------------ *
 * grain — animated film grain over the whole page
 * ------------------------------------------------------------------ */
/**
 * Grain, rendered ONCE into a tile and left alone.
 *
 * The obvious implementation — a full-viewport fixed canvas with
 * `mix-blend-mode`, repainted a few times a second — measured at 6.9fps while
 * scrolling. Two separate mistakes:
 *
 *   1. A blend mode on a full-screen fixed layer forces the compositor to
 *      re-blend the ENTIRE page every frame of every scroll. This is the
 *      single most expensive thing you can put on a page for free.
 *   2. Grain does not need to animate. Texture is texture. Repainting it is
 *      spending frame budget on something nobody can perceive.
 *
 * So: one tile, baked to a data URI, tiled as a plain background on a fixed
 * layer with no blend mode. Zero per-frame cost after the first paint.
 *
 * @returns {Function} destroy
 */
export function grain({ opacity = 0.05, tile = 160, mount = document.body } = {}) {
  if (REDUCE) return () => {};

  const off = document.createElement("canvas");
  off.width = off.height = tile;
  const octx = off.getContext("2d");
  const img = octx.createImageData(tile, tile);
  for (let i = 0; i < img.data.length; i += 4) {
    const v = (Math.random() * 255) | 0;
    img.data[i] = img.data[i + 1] = img.data[i + 2] = v;
    // carry the grain in the alpha channel so it darkens and lightens evenly
    img.data[i + 3] = 26;
  }
  octx.putImageData(img, 0, 0);

  const layer = document.createElement("div");
  layer.className = "cu-grain";
  layer.setAttribute("aria-hidden", "true");
  Object.assign(layer.style, {
    position: "fixed", inset: "0", pointerEvents: "none", zIndex: "9998",
    opacity: String(opacity),
    backgroundImage: `url(${off.toDataURL("image/png")})`,
    backgroundRepeat: "repeat",
  });
  mount.appendChild(layer);

  return function destroy() { layer.remove(); };
}

/* ------------------------------------------------------------------ *
 * orb — a displaced sphere with fresnel, driven by pointer and scroll
 * ------------------------------------------------------------------ */
const ORB_VERT = `
  uniform float uTime, uAmp, uVelocity;
  varying vec3 vNormal, vPos;

  vec3 hash3(vec3 p){
    p = vec3(dot(p, vec3(127.1,311.7,74.7)), dot(p, vec3(269.5,183.3,246.1)), dot(p, vec3(113.5,271.9,124.6)));
    return -1.0 + 2.0 * fract(sin(p) * 43758.5453123);
  }
  float noise(vec3 p){
    vec3 i = floor(p), f = fract(p);
    vec3 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(mix(dot(hash3(i+vec3(0,0,0)), f-vec3(0,0,0)), dot(hash3(i+vec3(1,0,0)), f-vec3(1,0,0)), u.x),
                   mix(dot(hash3(i+vec3(0,1,0)), f-vec3(0,1,0)), dot(hash3(i+vec3(1,1,0)), f-vec3(1,1,0)), u.x), u.y),
               mix(mix(dot(hash3(i+vec3(0,0,1)), f-vec3(0,0,1)), dot(hash3(i+vec3(1,0,1)), f-vec3(1,0,1)), u.x),
                   mix(dot(hash3(i+vec3(0,1,1)), f-vec3(0,1,1)), dot(hash3(i+vec3(1,1,1)), f-vec3(1,1,1)), u.x), u.y), u.z);
  }

  void main(){
    vNormal = normalize(normalMatrix * normal);
    float n = noise(position * 1.5 + vec3(0.0, uTime * 0.25, 0.0));
    float amp = uAmp * (1.0 + abs(uVelocity) * 0.5);
    vec3 p = position + normal * n * amp;
    vPos = p;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
  }
`;

const ORB_FRAG = `
  precision highp float;
  uniform vec3 uA, uB, uC;
  varying vec3 vNormal, vPos;

  void main(){
    vec3 n = normalize(vNormal);
    float fres = pow(1.0 - abs(dot(n, vec3(0.0, 0.0, 1.0))), 2.0);
    float band = smoothstep(-1.0, 1.0, vPos.y);
    vec3 col = mix(uA, uB, band);
    col = mix(col, uC, fres);
    gl_FragColor = vec4(col, 1.0);
  }
`;

/**
 * A soft, slowly deforming object. Presence without a model file.
 * @returns {Function} destroy
 */
export function orb(THREE, {
  mount,
  colors = ["#1b3cf0", "#ffd9c2", "#ffffff"],
  amp = 0.28,
  maxDpr = 1.2,
  fps = 30,
  velocitySource = null,
} = {}) {
  if (!mount || REDUCE || !supported() || !THREE) return () => {};

  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true");
  Object.assign(canvas.style, { position: "absolute", inset: "0", width: "100%", height: "100%" });
  mount.prepend(canvas);

  const dprCap = () => Math.min(window.devicePixelRatio, window.innerWidth < 800 ? 1.25 : maxDpr);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(dprCap());

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
  camera.position.z = 4.2;

  const uniforms = {
    uTime: { value: 0 }, uAmp: { value: amp }, uVelocity: { value: 0 },
    uA: { value: hexToVec3(THREE, colors[0]) },
    uB: { value: hexToVec3(THREE, colors[1]) },
    uC: { value: hexToVec3(THREE, colors[2]) },
  };

  const mesh = new THREE.Mesh(
    /* detail 48 is 20 x 49^2 = ~48k triangles, each running a 3D noise in the
       vertex shader every frame. Detail 14 is ~4.5k and visually identical at
       this scale — the displacement is low-frequency. */
    new THREE.IcosahedronGeometry(1.35, 11),
    new THREE.ShaderMaterial({ vertexShader: ORB_VERT, fragmentShader: ORB_FRAG, uniforms })
  );
  scene.add(mesh);

  const resize = () => {
    const w = mount.clientWidth, h = mount.clientHeight;
    renderer.setSize(w, h, false);
    renderer.setPixelRatio(dprCap());
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  };
  resize();
  window.addEventListener("resize", resize);

  const target = { x: 0, y: 0 };
  const onMove = (e) => {
    target.x = (e.clientX / window.innerWidth) * 2 - 1;
    target.y = -((e.clientY / window.innerHeight) * 2 - 1);
  };
  window.addEventListener("pointermove", onMove, { passive: true });

  let raf = 0, running = false, last = performance.now(), vel = 0, lastDraw = 0;
  const minGap = 1000 / fps;
  const tick = (now) => {
    raf = requestAnimationFrame(tick);
    if (now - lastDraw < minGap) return;
    const dt = Math.min((now - last) / 1000, 0.05); last = now; lastDraw = now;
    uniforms.uTime.value += dt;
    mesh.rotation.y += dt * 0.18;
    mesh.rotation.x += (target.y * 0.35 - mesh.rotation.x) * 0.04;
    mesh.rotation.z += (target.x * -0.25 - mesh.rotation.z) * 0.04;
    if (velocitySource) {
      const raw = Math.max(-3, Math.min(3, (velocitySource() || 0) / 900));
      vel += (raw - vel) * 0.08;
      uniforms.uVelocity.value = vel;
    }
    renderer.render(scene, camera);
  };
  const start = () => { if (!running) { running = true; last = performance.now(); raf = requestAnimationFrame(tick); } };
  const stop = () => { running = false; cancelAnimationFrame(raf); };
  const io = new IntersectionObserver(([e]) => (e.isIntersecting ? start() : stop()), { threshold: 0.08 });
  io.observe(canvas);

  return function destroy() {
    stop(); io.disconnect();
    window.removeEventListener("resize", resize);
    window.removeEventListener("pointermove", onMove);
    mesh.geometry.dispose(); mesh.material.dispose(); renderer.dispose();
    canvas.remove();
  };
}

/* ------------------------------------------------------------------ *
 * distort — images that warp under pointer and scroll speed
 * ------------------------------------------------------------------ */
const DISTORT_FRAG = `
  precision highp float;
  varying vec2 vUv;
  uniform sampler2D uTex;
  uniform float uHover, uVelocity, uAmount, uTime;
  uniform vec2 uPointer, uCover;

  void main(){
    // preserve the image's aspect the way object-fit: cover would
    vec2 uv = (vUv - 0.5) * uCover + 0.5;

    vec2 toP = uv - uPointer;
    float d  = exp(-dot(toP, toP) * 6.0) * uHover;

    uv += toP * d * uAmount;
    uv.y += sin(uv.x * 5.0 + uTime) * uVelocity * 0.03;

    // chromatic split scaled by how hard the page is moving
    float split = (d * 0.006) + abs(uVelocity) * 0.004;
    float r = texture2D(uTex, uv + vec2(split, 0.0)).r;
    vec4  g = texture2D(uTex, uv);
    float b = texture2D(uTex, uv - vec2(split, 0.0)).b;

    gl_FragColor = vec4(r, g.g, b, g.a);
  }
`;

/**
 * Replaces an <img> with a WebGL surface that distorts. Falls back to leaving
 * the original image exactly as it was.
 * @returns {Function} destroy
 */
export function distort(THREE, target, {
  amount = 0.22, maxDpr = 1.75, velocitySource = null,
} = {}) {
  const img = typeof target === "string" ? document.querySelector(target) : target;
  if (!img || REDUCE || !supported() || !THREE) return () => {};

  const wrap = document.createElement("div");
  wrap.className = "cu-distort";
  wrap.style.position = "relative";
  wrap.style.overflow = "hidden";
  img.parentNode.insertBefore(wrap, img);
  wrap.appendChild(img);
  img.style.opacity = "0";

  const canvas = document.createElement("canvas");
  Object.assign(canvas.style, { position: "absolute", inset: "0", width: "100%", height: "100%" });
  wrap.appendChild(canvas);

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, maxDpr));
  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

  const tex = new THREE.TextureLoader().load(img.currentSrc || img.src, fit);
  tex.minFilter = THREE.LinearFilter;

  const uniforms = {
    uTex: { value: tex },
    uHover: { value: 0 },
    uVelocity: { value: 0 },
    uAmount: { value: amount },
    uTime: { value: 0 },
    uPointer: { value: new THREE.Vector2(0.5, 0.5) },
    uCover: { value: new THREE.Vector2(1, 1) },
  };

  const quad = new THREE.Mesh(
    new THREE.PlaneGeometry(2, 2),
    new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader: DISTORT_FRAG, uniforms, transparent: true })
  );
  scene.add(quad);

  function fit() {
    const w = wrap.clientWidth, h = wrap.clientHeight;
    renderer.setSize(w, h, false);
    const ia = (tex.image?.width || 1) / (tex.image?.height || 1);
    const ba = w / h;
    uniforms.uCover.value.set(ba > ia ? 1 : ia / ba, ba > ia ? ba / ia : 1);
  }
  fit();
  window.addEventListener("resize", fit);

  const onMove = (e) => {
    const r = wrap.getBoundingClientRect();
    uniforms.uPointer.value.set((e.clientX - r.left) / r.width, 1 - (e.clientY - r.top) / r.height);
  };
  const onEnter = () => gsap?.to(uniforms.uHover, { value: 1, duration: 0.5, ease: "power3.out" });
  const onLeave = () => gsap?.to(uniforms.uHover, { value: 0, duration: 0.6, ease: "power3.out" });
  wrap.addEventListener("pointermove", onMove, { passive: true });
  wrap.addEventListener("pointerenter", onEnter);
  wrap.addEventListener("pointerleave", onLeave);

  let raf = 0, running = false, vel = 0, last = performance.now();
  const tick = (now) => {
    raf = requestAnimationFrame(tick);
    const dt = Math.min((now - last) / 1000, 0.05); last = now;
    uniforms.uTime.value += dt;
    if (velocitySource) {
      const raw = Math.max(-3, Math.min(3, (velocitySource() || 0) / 900));
      vel += (raw - vel) * 0.08;
      uniforms.uVelocity.value = vel;
    }
    renderer.render(scene, camera);
  };
  const start = () => { if (!running) { running = true; last = performance.now(); raf = requestAnimationFrame(tick); } };
  const stop = () => { running = false; cancelAnimationFrame(raf); };
  const io = new IntersectionObserver(([e]) => (e.isIntersecting ? start() : stop()));
  io.observe(wrap);

  return function destroy() {
    stop(); io.disconnect();
    window.removeEventListener("resize", fit);
    wrap.removeEventListener("pointermove", onMove);
    wrap.removeEventListener("pointerenter", onEnter);
    wrap.removeEventListener("pointerleave", onLeave);
    quad.geometry.dispose(); quad.material.dispose(); tex.dispose(); renderer.dispose();
    canvas.remove(); img.style.opacity = ""; wrap.parentNode?.insertBefore(img, wrap); wrap.remove();
  };
}
