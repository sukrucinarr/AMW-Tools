# Changelog

All notable changes to Game Lag Reducer. Dates are local time.

## [0.2.0] — 2026-07-23

### Added — MaxFPS Flat tier (aggressive visual/poly reduction)

- **`Flat (Max FPS)` preset** (`preset-flat`): flat pixel shaders, compute/tessellation/geometry shaders off, MSAA off, low mips. Keeps the vertex shader so silhouettes stay correct (flat grey scene, game still runnable). Supersedes `Low (Max FPS)`, which uses the visually-breaking simplified-vertex path.
- **4 new tweak knobs** (`DisableGeometryShader`, `MsaaOff`, `SkipSmallDraws`, `SkipSmallDrawThreshold`) wired through the existing JSON IPC (C# model ↔ C++ struct ↔ hand-rolled parser). Exposed in the profile editor under an "Experimental" group.
- **D3D11 — geometry shader off**: `CreateGeometryShader` + `CreateGeometryShaderWithStreamOutput` → `E_FAIL` (engines fall back to the VS path).
- **D3D11 — MSAA off**: `CreateTexture2D` forces `SampleDesc.Count=1, Quality=0` on MSAA render targets.
- **D3D11 — experimental small-draw cull** (off by default): vtable-hooks 7 `ID3D11DeviceContext` draw methods and drops draws whose `IndexCount*InstanceCount` is below a threshold. ⚠️ Can hide UI text/quads — gated behind its own checkbox.
- **OpenGL — stage-aware GLSL substitution**: `glShaderSource` now classifies the uploaded source and substitutes a flat fragment shader (`SimplifyPixelShaders`) or a no-op compute shader (`SkipComputeShaders`). Vertex shaders are never substituted (keep silhouette). Also `glDisable(GL_MULTISAMPLE)` when `MsaaOff`.
- **Vulkan Phase 1**: intercepts `vkCreateGraphicsPipelines` to strip tessellation-control/eval + geometry stages (`disableTessellation`/`disableGeometryShader`) and force `rasterizationSamples=1` (`msaaOff`). Per-call mutable copies, fail-soft try/catch. No SPIR-V editing needed.
- **`glsl_classify`** pure module (`ClassifyGlsl` + `ExtractVersionLine`) with a unit-tested CMake target — the first real automated test in the project.
- **`Launcher.SmokeTests`** console exe: regression test for preset seeding + `Tweaks` JSON round-trip.
- **App icon** (`app.ico`, multi-res 16–256) generated via `tools/gen_icon.py` (Pillow, no network). Embedded in the exe and the window.

### Changed

- README: "How it works" diagram, new "Visual reduction — what it does and cannot" section (honest about the mesh-decimation limit), Phase 9 status row, arch entries for new files, GLSL test build instructions.
- CONTRIBUTING: project layout (+ `Launcher.SmokeTests/`, `HookDll/tests/`, `tools/`), IPC field count (~12 → ~16), warning that `ID3D11DeviceContext` draw-hook vtable indices are non-contiguous and must be re-verified against `d3d11.h`.
- Version bumped to `0.2.0` (csproj + header + footer). Stale "Phase 7" footer text replaced.

### Known limitations

- **Vulkan Phase 2** (flat/no-op SPIR-V substitution) was **not** done — there is no SPIR-V toolchain (glslangValidator/SPIRV-Tools) on the build machine. Phase 1 (tess/GS strip + MSAA) still works without it.
- **Mesh / triangle decimation is not possible at the API-hook layer** — meshes are already on the GPU and constant-buffer layouts are engine-specific. Poly reduction here comes only from disabling tessellation/GS (removing amplification) plus the optional small-draw cull.
- Manual game testing (the real end-to-end hook verification) is user-side; no automated hook harness exists.

## [0.1.0] — 2026-07-21

Initial release. Launcher (WPF .NET 8) + HookDll (C++20) covering Phases 1–8:
launcher scaffold, game library, engine/anti-cheat detection, DLL injection,
IPC named pipe, DXGI/D3D11 vtable hooks (Present/ResizeBuffers/Create*Shader),
DXBC capture/cache/disasm, no-op compute replacement, FPS cap, render scale,
OpenGL/Vulkan IAT hooks (capture-only), profile system + presets, shader cache UI.
