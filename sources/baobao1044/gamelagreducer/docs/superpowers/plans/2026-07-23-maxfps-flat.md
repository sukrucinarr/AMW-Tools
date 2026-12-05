# MaxFPS Flat — Implementation Plan

> Approved 2026-07-23. Spec: `docs/superpowers/specs/2026-07-22-maxfps-flat-design.md`.

## Goal

Push GPU load as low as possible while keeping the game runnable (flat
silhouette visible, no crash, HUD still draws). The "tối đa ép FPS" tier.

## Architecture

Shared `Tweaks` fields carry 4 new knobs through the existing JSON IPC. D3D11
gets vtable hooks for GS/MSAA/small-draw. OpenGL upgrades `glShaderSource`
from capture-only to stage-aware GLSL substitution. Vulkan strips tess/GS
stages + forces `rasterizationSamples=1` at pipeline-create (Phase 1, no
SPIR-V); Phase 2 SPIR-V substitution is optional and was skipped (no SPIR-V
toolchain on the build machine).

## Spec corrections (override spec text)

- §4.5 VK stage bits were wrong. Correct: `VERTEX=0x1, TESS_CONTROL=0x2,
  TESS_EVAL=0x4, GEOMETRY=0x8, FRAGMENT=0x10, COMPUTE=0x20`.
- §4.3 small-draw `ID3D11DeviceContext` vtable indices: non-contiguous —
  `DrawIndexed=12, Draw=13, DrawIndexedInstanced=20, DrawInstanced=21,
  DrawAuto=38, DrawIndexedInstancedIndirect=39, DrawInstancedIndirect=40`.

## Tasks (all completed 2026-07-23)

1. **Tweaks fields** — 4 new (C# + C++ struct + IPC parser): `DisableGeometryShader`,
   `MsaaOff`, `SkipSmallDraws`, `SkipSmallDrawThreshold`. `HasAnyTweak` extended.
2. **`Flat (Max FPS)` preset** — id `preset-flat`, RenderScale 0.5, MaxMip 8,
   LodBias 2.0, PS/Compute/Tess/GS/MSAA off, VS kept, `SkipSmallDraws=false`.
3. **Profile editor UI** — 3 checkboxes + threshold spinner under "Experimental".
4. **D3D11 GS off** — `CreateGeometryShader` + `...WithStreamOutput` → E_FAIL.
5. **D3D11 MSAA off** — `CreateTexture2D` → `SampleDesc.Count=1, Quality=0`.
6. **D3D11 small-draw cull** (experimental) — 7 `ID3D11DeviceContext` draw hooks.
7. **GLSL classify + version extractor** (TDD) — `glsl_classify.h/.cpp` + tests.
8. **OpenGL** — stage-aware GLSL substitution (flat fragment, no-op compute) + `glDisable(GL_MULTISAMPLE)`.
9. **Vulkan Phase 1** — strip tess/GS stages + `rasterizationSamples=1` at
   `vkCreateGraphicsPipelines` (per-call mutable copies, fail-soft try/catch).
10. **Vulkan Phase 2** (optional) — SKIPPED: no SPIR-V toolchain on build machine.
11. **README** — honest limits section + preset note + status row + arch entries.
12. **Final verify** — clean build (0 new warnings) + `glsl_classify_tests` ALL
    PASS + `Launcher.SmokeTests` ALL PASS.

## Testing

- Pure functions (`ClassifyGlsl`, `ExtractVersionLine`) → real TDD via
  `glsl_classify_tests` CMake target.
- Preset + Tweaks round-trip → `Launcher.SmokeTests` console exe.
- Everything else → build (zero new `/W4` warnings) + manual game test + IPC log
  (no full hook harness exists; hooks cannot be driven in CI without a real
  GPU + game). Manual game test remains user-side.
