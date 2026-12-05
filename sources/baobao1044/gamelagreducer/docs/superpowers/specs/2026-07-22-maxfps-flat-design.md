# MaxFPS Flat — Aggressive Visual/Poly Reduction

**Date:** 2026-07-22
**Status:** Approved (design) → pending implementation plan
**Scope:** HookDll (C++) + Launcher (C#) tweaks/presets

## 1. Goal

Push GPU load as low as possible while keeping the game **runnable** (flat
silhouette visible, no crash, UI/HUD still draws). User accepted that visuals
break (flat grey scene is fine). This is the "tối đa ép FPS" / "flat tối thiểu,
game chạy" tier.

This closes three gaps in the current project, surfaced during review:

1. **Shader removal is shallow/wrong.** `SimplifyVertexShaders` replaces the VS
   with one that only copies `pos` (no MVP multiply) — geometry renders wrong,
   it is not "simplification". Pixel shader "simplification" = nuke *every* PS to
   flat grey, with no post-process detection. OpenGL `glShaderSource` and Vulkan
   `vkCreateShaderModule` only *capture* shaders, they never modify them — so on
   GL/VK games the tweaks do nothing.
2. **Visual removal is nearly absent.** No MSAA disabling (swapchain creation is
   not hooked, only `ResizeBuffers`). No post-process pass detection (no
   fullscreen-triangle/quad heuristic). No draw-call skipping.
3. **Poly reduction is one knob.** Only `DisableTessellation`. No geometry
   shader disabling, no draw-call cull, no LOD forcing.

## 2. Non-goals

- True mesh decimation / re-tessellation. By the time vertex/index buffers are
  visible at the API layer the mesh is already on the GPU and constant-buffer
  layouts are engine-specific. Out of scope; documented as a hard limit.
- D3D12. Not currently hooked; lifting to D3D12 (command-list/PSO model) is a
  separate, larger project.
- Anti-cheat compatibility. Existing README warning still applies.
- Keeping visuals pretty. Flat grey is the intended result.

## 3. Design principles

- **Default-safe, opt-in aggressive.** Built-in tweak flags default off; the new
  `MaxFPS Flat` preset turns the safe aggressive set on. Risky knobs (small-draw
  cull) ship **off** even inside the preset, so a user who just selects the
  preset still gets "game runs".
- **Never replace the vertex shader.** Flat is achieved by replacing only the
  **pixel/fragment** stage. Keeping the original VS preserves silhouette (MVP
  still applied by the game's VS). The existing `SimplifyVertexShaders` path is
  left in code but is **not** used by the preset and is documented as
  visually-breaking.
- **Per-API, stage-aware.** D3D11 gets the full set. GL and Vulkan get the
  shader-stage flattening + tessellation/GS/MSAA disabling ported up from
  capture-only. Small-draw cull is D3D11-only this round (VK draw hooks are the
  highest-risk surface; GL draw cull is low value).
- **Fail soft.** Any hook that cannot do its job logs and forwards the original
  call unchanged. The host game must never crash because of a hook.

## 4. Changes by component

### 4.1 Shared data — `Tweaks` (C# `Launcher/Models/Tweaks.cs` + C++ struct in
`HookDll/include/ipc_client.h`)

Add four fields, mirrored across both sides and carried over the existing IPC
JSON:

| Field | C# type | C++ type | Default | Meaning |
|-------|---------|----------|---------|---------|
| `DisableGeometryShader` | `bool` | `bool` | `false` | `E_FAIL` `CreateGeometryShader` / strip GS stage from VK pipelines |
| `MsaaOff` | `bool` | `bool` | `false` | Force `SampleDesc.Count=1` on D3D11 textures; `glDisable(GL_MULTISAMPLE)`; VK `rasterizerSamples=1` |
| `SkipSmallDraws` | `bool` | `bool` | `false` | (D3D11 only) Drop draw calls below threshold — **experimental, off by default even in preset** |
| `SkipSmallDrawThreshold` | `int` | `int` | `256` | `IndexCount*InstanceCount < threshold` → drop the draw |

`Tweaks.HasAnyTweak` (C#) extended to include the new bools. IPC struct byte
layout stays JSON (already hand-rolled), so no ABI concern.

### 4.2 Launcher

- **New built-in preset** `Flat (Max FPS)` (id `preset-flat`), added in
  `Launcher/Models/Profile.cs::CreateBuiltInPresets()` alongside the existing
  Low/Medium/Balanced. Sets:
  `SimplifyPixelShaders=true`, `SkipComputeShaders=true`,
  `DisableTessellation=true`, `DisablePostProcessing=true`,
  `DisableGeometryShader=true`, `MsaaOff=true`, `MaxTextureMipLevel=8`,
  `LodBias=+2.0`, `RenderScaleMode=Scale`, `RenderScale=0.5`,
  `SimplifyVertexShaders=false`, `SkipSmallDraws=false`.
- **Relationship to the existing `Low (Max FPS)` preset:** that preset sets
  `SimplifyVertexShaders=true`, which uses the visually-breaking VS path (no MVP
  → warped geometry). It is left unchanged to avoid surprising games already
  assigned to it, but `Flat (Max FPS)` supersedes it as the recommended
  max-FPS tier because it keeps the VS (correct silhouette) while flattening via
  the pixel stage + the new poly/visual knobs. The README notes this.
- **Profile editor** (`ProfileEditorWindow.xaml`): add checkboxes + a numeric
  spinner for `SkipSmallDrawThreshold` under a clearly-marked "Experimental"
  group. The threshold control is disabled unless `SkipSmallDraws` is checked.
- **README**: update the "How it works" + status table; add a "Visual reduction
  — what it does and what it cannot" section explaining the mesh-decimation hard
  limit honestly.

### 4.3 D3D11 (`HookDll/src/d3d11_hook.cpp` + `shader_modifier.cpp`)

1. **Geometry shader off.** Hook `CreateGeometryShader` (vtable 13) and
   `CreateGeometryShaderWithStreamOutput` (vtable 14). When
   `DisableGeometryShader`, return `E_FAIL` and null the out-pointer (same
   pattern as the existing hull/domain hook). Engines fall back to the VS path.
2. **MSAA off.** Hook `CreateTexture2D` (vtable 5). When `MsaaOff` and the
   desc's `SampleDesc.Count > 1`, mutate a copy of the desc to `Count=1,
   Quality=0` before forwarding. Affects render-target / depth-stencil textures
   (where MSAA lives); shader-resource textures with `Count=1` are untouched.
3. **Small-draw cull (experimental).** Obtain the immediate context from the
   dummy device (`device->GetImmediateContext(&ctx)`), vtable-hook
   `DrawIndexed` (12), `DrawIndexedInstanced` (13), `Draw` (14),
   `DrawInstanced` (15), `DrawAuto` (16), `DrawIndexedInstancedIndirect` (18),
   `DrawInstancedIndirect` (19) on `ID3D11DeviceContext`. Per function, the
   count used for the threshold test is:
   - `DrawIndexed(IndexCount, StartIndex, BaseVertex)` → `IndexCount`
   - `DrawIndexedInstanced(IndexCountPerInstance, InstanceCount, …)` → `IndexCountPerInstance * InstanceCount`
   - `Draw(VertexCount, StartVertex)` → `VertexCount`
   - `DrawInstanced(VertexCountPerInstance, InstanceCount, …)` → `VertexCountPerInstance * InstanceCount`
   - `DrawAuto()` → never culled (count not known on CPU); pass through.
   - `DrawIndexedInstancedIndirect` / `DrawInstancedIndirect` → never culled
     (count lives in a GPU buffer, not visible on CPU); pass through.
   If `SkipSmallDraws` and `count < SkipSmallDrawThreshold`, return without
   calling the original. Guard with a logged cap (first 5 dropped draws) to
   avoid log spam.
   - **Known risk, documented:** small UI quads / text draws often have low
     index counts and can be dropped, causing missing HUD. This is why the flag
     is off by default and lives behind a separate checkbox.
4. **Flat pixel shader** — keep the existing `GetSimplePixelBytecode` flat-grey
   shader; it already does the right thing for the "flat" tier. No change to the
   shader body. The `SimplifyPixelShaders || DisablePostProcessing` condition
   stays (both still route to flat).
5. **Vertex shader** — do **not** replace. Leave the existing
   `SimplifyVertexShaders` code path (so power users can still flip it), but the
   preset leaves it `false`. Add a code comment that this path is
   visually-breaking and intentionally not preset-default.
6. Sampler LOD / max-mip (`CreateSamplerState`) — unchanged, already correct.

### 4.4 OpenGL (`HookDll/src/opengl_hook.cpp`)

Upgrade `glShaderSource` from capture-only to stage-aware rewrite:

- After concatenating the source string, classify it (`ClassifyGlsl`):
  - **Fragment** if it contains `gl_FragColor` (legacy) OR `layout(location =` followed by `out` on the same line OR a non-void `out vec4` declaration (modern). These are fragment-only markers.
  - **Vertex** if it contains `gl_Position` and not `gl_FragColor`.
  - **Compute** if it contains `layout(local_size`.
  - **Unknown** otherwise → never substitute (pass through).
- When `SimplifyPixelShaders` and stage == Fragment → substitute a flat fragment
  source. Extract the original's `#version ...` line (if present) and prepend it
  to the flat body; if no `#version` line is found, prepend `#version 330 core`.
  Flat body:
  `out vec4 fragColor; void main(){ fragColor = vec4(0.35, 0.35, 0.35, 1.0); }`
- When `SkipComputeShaders` and stage == Compute → substitute
  `layout(local_size_x = 1, local_size_y = 1, local_size_z = 1) in;\nvoid main(){}`
  (with the original `#version` line prepended, or `#version 430 core`).
- **Vertex source is never substituted** (same principle as D3D11: keep
  silhouette).
- Still call `ShaderCache::SaveOriginal` with the *original* combined source
  before substituting (capture stays lossless).
- In `HookWglSwapBuffers`: when `MsaaOff`, call `glDisable(GL_MULTISAMPLE)`. (GL
  enum constant 0x809D — define locally to avoid pulling GL headers.)

Unit-testable helper: `static ShaderStage ClassifyGlsl(std::string_view src)`
— pure function, easy to test with sample strings. (No test harness exists in
the project; this is the one function worth a tiny standalone test if a harness
is added later — noted as optional.)

### 4.5 Vulkan (`HookDll/src/vulkan_hook.cpp`) — two phases

**Phase 1 (no SPIR-V needed — primary deliverable):**

Extend `vkGetDeviceProcAddr` interception to also return trampolines for
`vkCreateGraphicsPipelines` and `vkCreateComputePipelines`.

In `HookVkCreateGraphicsPipelines`:
- The pipeline-create struct stores `pStages` as a pointer to a
  `const VkPipelineShaderStageCreateInfo` array of length `stageCount`. We must
  not mutate the game's array (it may be `const`/read-only), so allocate a
  per-call mutable copy: a `std::vector<VkPipelineShaderStageCreateInfo>`
  containing *copies of the stage structs we keep* (we never mutate the contents
  of an individual stage struct, we only drop entries), and repoint
  `pStages`/`stageCount` at our vector. Walk the stages; drop any stage whose
  `stage` field is `VK_SHADER_STAGE_TESSELLATION_CONTROL` (0x10),
  `TESSELLATION_EVALUATION` (0x20), or `GEOMETRY` (0x04) when the matching flag
  is set (`DisableTessellation` / `DisableGeometryShader`). Keep vertex +
  fragment stages.
- When `MsaaOff` and `pMultisampleState` is non-null, allocate a per-call copy
  of the `VkPipelineMultisampleStateCreateInfo` struct, set
  `rasterizationSamples = 1` (`VK_SAMPLE_COUNT_1_BIT`), repoint
  `pMultisampleState` at it.
- Forward to the original with the patched struct(s). The vectors are local
  stack temporaries; valid for the duration of the forwarded call.
- **Validation:** before building the copies, null-check `pCreateInfo`,
  `pCreateInfos[i].pStages`, and (if mutating) `pMultisampleState`. If anything
  looks off or `stageCount` is 0, forward the *original* unchanged and log.

In `HookVkCreateComputePipelines`:
- When `SkipComputeShaders`, return `VK_ERROR_FEATURE_NOT_PRESENT` for each
  pipeline (engines treat compute as optional) **only if** we judge it safe —
  i.e. only when `pCreateInfos[i].basePipelineHandle == 0` (not a derivative we
  must produce). Otherwise forward unchanged. Conservative: if unsure, forward.

**Phase 2 (SPIR-V bytecode substitution — highest risk, time-boxed):**

Replace the fragment `VkShaderModule` with a flat SPIR-V blob and compute with a
no-op SPIR-V blob. Two static byte arrays embedded in the .cpp.

- **Risk:** the blob must be a valid SPIR-V module matching the original's
  entry-point name and execution model, or `vkCreateShaderModule` /
  `vkCreateGraphicsPipelines` validation layers reject it. We have no SPIR-V
  toolchain on the build machine.
- **Mitigation:** hand-author minimal SPIR-V (a fragment shader returning
  `vec4(0.35)` and an empty `main` compute) using the known binary layout, or
  precompile with `glslangValidator` if available at build time. Validate by
  loading with validation layers enabled on one test game.
- **Fallback if Phase 2 cannot validate:** ship Phase 1 only (tess/GS off +
  MSAA off, no flat). Phase 2 is explicitly **optional** in the implementation
  plan — it does not block Phase 1 value.

### 4.6 Shader cache & IPC

No structural changes. New tweak fields ride the existing JSON IPC. The flat
GLSL / flat SPIR-V blobs are static constants in their respective hook files,
not cached to disk.

## 5. Error handling

- Every new hook: on dummy-device/vtable fetch failure → log via `HOOK_LOG` /
  `IPC_LOG`, return `false` from `Install`, do not patch. Game proceeds without
  that hook.
- `E_FAIL` (D3D11 GS) / `VK_ERROR_FEATURE_NOT_PRESENT` (VK compute) return:
  engines have fallback paths; if an engine *requires* the stage and crashes,
  the user turns off that flag. Flags are deliberately separate (not one "kill
  all") so a problematic one can be disabled independently.
- VK pipeline patching: any malformed input → forward original, log once.
- Small-draw cull: if the immediate context vtable hook fails to install, set
  an internal flag so the cull path is a no-op even if `SkipSmallDraws` is later
  turned on.

## 6. Testing / verification

- **Build:** `cd HookDll && cmake --build build --config Release` (expect zero
  new warnings under MSVC `/W4`) and `cd Launcher && dotnet build`. Both must
  succeed.
- **Manual D3D11:** pick a known D3D11 title, apply `MaxFPS Flat` preset,
  launch via the launcher. Expect: flat grey scene, silhouette correct (no
  warped geometry), FPS up vs. baseline, no crash, HUD visible (because
  `SkipSmallDraws` is off). Then toggle `SkipSmallDraws` and confirm some
  draws vanish (HUD may degrade — expected).
- **Manual OpenGL:** if a GL title is available, confirm fragment flattening
  fires (IPC log shows "fragment → flat") and `glDisable(GL_MULTISAMPLE)` runs.
- **Manual Vulkan:** on a Vulkan title, confirm Phase 1 (IPC log shows stage
  strip / MSAA=1). Phase 2 attempted only if a SPIR-V blob validates.
- **IPC log** is the primary evidence channel; capture relevant lines into the
  PR/commit message.
- **No automated hook test suite** exists in this project and is out of scope
  to add; verification is build + manual + IPC-log-driven.

## 7. Honest limits (to be written into the README)

- Mesh / triangle **decimation** is not possible at the API-hook layer (meshes
  are already on the GPU; CB layouts are engine-specific). Poly reduction comes
  only from: disabling tessellation (removes amplification), disabling geometry
  shaders (removes amplification), and (experimental, D3D11) culling small
  draws. On scenes that lean on tessellation/GS this is a large win; on scenes
  that don't, it is modest.
- This tool competes with engine-side low-quality settings only where the engine
  exposes no such setting or the user wants a floor lower than the engine
  offers.

## 8. Out of scope for this spec (future)

- D3D12 hooks.
- VK small-draw cull (`vkCmdDraw*` interception).
- GL small-draw cull.
- Mesh decimation / LOD forcing at buffer-creation time (requires engine
  cooperation).
- Automatic post-process pass detection beyond "flatten all fragment shaders"
  (e.g. fullscreen-triangle heuristic) — the flat tier intentionally flattens
  everything, so detection is unnecessary for this tier.
