# Game Lag Reducer

> **GitHub:** https://github.com/baobao1044/GameLagReducer

> Open-source launcher that reduces GPU render load by hooking into a game's graphics pipeline and simplifying shaders at runtime.

⚠️ **WARNING**: Injecting into games with anti-cheat (EasyAntiCheat, BattlEye, Vanguard, etc.) may result in a **permanent ban**. The launcher warns you before launching such games, but you use it at your own risk.

## How it works

```
Launcher (WPF .NET 8)  ──inject──▶  HookDll (C++ native)
- Game library (JSON)              - DXGI/D3D11 vtable hook (Present/ResizeBuffers/Create*Shader/CreateTexture2D/Draw*)
- Profile (preset + per-game)       - OpenGL IAT hook (wglSwapBuffers/glShaderSource)
- Engine auto-detect                - Vulkan IAT hook (vkGetDeviceProcAddr -> vkCreate*Pipelines)
- Anti-cheat detect                - Shader capture → cache → user replacement
- IPC named pipe                   - Flat pixel shader (GLSL/DXBC), no-op compute (GLSL)
- Shader cache management          - Tessellation/GS disable, MSAA off (3 APIs)
                                    - FPS cap (Present throttle), render scale (ResizeBuffers)
                                    - Experimental small-draw cull (D3D11, off by default)
```

Instead of editing config files, the launcher injects a native DLL into the game process that hooks the graphics API (DXGI/D3D11/OpenGL/Vulkan), captures shaders at runtime, and applies runtime tweaks (skip compute shaders, render scale, FPS cap, flat pixel shaders, tessellation/GS off, MSAA off). Users can also drop replacement shader bytecode (`.repl.bin`) into the cache to swap shaders on the fly. This reduces GPU workload and increases FPS.

## Visual reduction — what it does and what it cannot

The `Flat (Max FPS)` preset (and the underlying tweak knobs) cut GPU load by:

- **Flat pixel shaders** — replaces pixel/fragment shaders with a flat-grey
  pass-through (D3D11 PS, GLSL fragment, Vulkan fragment via Stage-2 only).
  The **vertex shader is intentionally kept**, so geometry silhouettes remain
  correct (you still see shapes, just flat grey).
- **Compute shaders off** — replaces compute with a no-op (D3D11, GLSL).
- **Tessellation off** — `E_FAIL` on hull/domain shaders (D3D11); strips
  tess-control/eval stages from Vulkan graphics pipelines. Removes per-vertex
  amplification on high-poly terrain/characters.
- **Geometry shaders off** — `E_FAIL` on `CreateGeometryShader` (D3D11); strips
  the geometry stage from Vulkan graphics pipelines. Removes another
  amplification stage.
- **MSAA off** — forces `SampleDesc.Count=1` on D3D11 render targets;
  `glDisable(GL_MULTISAMPLE)` for OpenGL; `rasterizationSamples=1` on Vulkan
  pipelines.
- **Low mips** — LOD bias + max-mip clamp on D3D11 samplers.
- **Experimental small-draw cull** (D3D11 only, off by default) — drops draw
  calls whose `IndexCount*InstanceCount` is below a threshold. ⚠️ Can hide UI
  text/quads (which often have low index counts), so it ships behind its own
  checkbox.

### What it **cannot** do (honest limit)

**Mesh / triangle decimation is not possible at the API-hook layer.** By the
time vertex/index buffers are visible to the hook, the mesh is already on the
GPU, and constant-buffer layouts (where the transform matrices live) are
engine-specific. So poly reduction here comes only from disabling tessellation
and geometry shaders (which remove *amplification*) plus the optional
small-draw cull — not from re-simplifying meshes. On scenes that lean on
tessellation/GS this is a large win; on scenes that don't, it's modest. For
mesh simplification, use the engine's own low-quality settings.

## Project status

| Phase | Status | Description |
|-------|--------|-------------|
| 1 — Foundation | ✅ Done | Launcher scaffold, game library, engine detect, anti-cheat detect |
| 2 — Injection engine | ✅ Done | CreateProcess + DLL inject, IPC named pipe |
| 3 — DXGI/D3D11 hook | ✅ Done | Vtable hook Present/ResizeBuffers/Create*Shader |
| 4 — Shader capture & replacement | ✅ Done | DXBC disasm/cache, no-op compute, user replacement |
| 5 — Tweak features | ✅ Done | FPS cap (Present throttle), render scale (ResizeBuffers) |
| 6 — OpenGL/Vulkan | ✅ Done | IAT hook `wglSwapBuffers`/`glShaderSource`, `vkGetDeviceProcAddr` → `vkCreateShaderModule`/`vkQueuePresentKHR` |
| 7 — Profile system | ✅ Done | Profile editor dialog, per-game profile assignment, export/import |
| 8 — Polish | ✅ Done | Shader cache management UI, docs, build guide |
| 9 — MaxFPS Flat | ✅ Done | Flat pixel shaders (D3D11/GL), tessellation/GS off (D3D11/VK), MSAA off (3 APIs), experimental small-draw cull (D3D11), `Flat (Max FPS)` preset |

## Build

### Prerequisites
- **.NET 8 SDK** (for the Launcher)
- **CMake 3.20+** and a **C++20 compiler** (MSVC recommended) (for HookDll)
- Windows 10/11 x64

### Launcher (C#)
```bash
cd Launcher
dotnet build
dotnet run
```

### HookDll (C++)
```bash
cd HookDll
cmake -B build -A x64
cmake --build build --config Release
```
The DLL is output to `Launcher/bin/HookDll/Release/HookDll.dll`.

To build + run the unit tests for the GLSL classifier (no GPU needed):
```bash
cmake --build build --config Release --target glsl_classify_tests
./build/Release/glsl_classify_tests.exe   # prints "ALL PASS"
```

### Publish a self-contained Launcher (optional)
```bash
cd Launcher
dotnet publish -c Release -r win-x64 --self-contained false -o publish
# Copy HookDll.dll into publish/HookDll/Release/ (see step above)
```
The resulting `publish/` folder is the distributable. Zip it to share.

## Usage

1. Launch `GameLagReducer.exe` (runs as administrator — required for DLL injection).
2. **Game Library** tab → click **+ Add Game** → browse to the game's `.exe`.
3. The launcher auto-detects the engine (Unity/Unreal/Custom) and flags anti-cheat.
4. **Profiles** tab → click **+ New Profile** → name it, tweak the knobs, Save.
   - Four built-in presets (Low/Medium/Balanced/Flat) are read-only starting points.
   - `Flat (Max FPS)` is the recommended max-FPS tier: flat pixel shaders,
     compute/tessellation/geometry shaders off, MSAA off, low mips. It keeps the
     vertex shader so silhouettes stay correct (flat grey scene). It supersedes
     `Low (Max FPS)`, which uses the visually-breaking simplified-vertex path.
   - Export/Import profiles as JSON to share with the community.
5. Back in **Game Library**, pick a profile from the dropdown next to each game.
6. Click **▶ Launch**. If the game has anti-cheat, confirm the warning dialog.
7. Watch the **Launch Log** tab for live hook status and telemetry.
8. **Settings** tab → inspect/clear the shader cache as needed.

## Architecture

- `Launcher/` — WPF .NET 8 app (UI + orchestration)
  - `Models/` — `Game`, `Profile`, `Tweaks` data models
  - `Services/` — `GameLibrary` (JSON storage), `EngineDetector`, `AntiCheatDetector`, `ProcessInjector`, `IpcServer`, `LaunchOrchestrator`, `ShaderCacheManager`
  - `ViewModels/` — UI wrappers for binding
  - `Converters/` — XAML value converters
  - `MainWindow.xaml` — main UI (Game Library, Launch Log, Profiles, Settings tabs)
  - `ProfileEditorWindow.xaml` — modal profile editor
- `HookDll/` — C++20 native DLL (injected into game process)
  - `src/dllmain.cpp` — DLL entry point, IPC worker, hook orchestration
  - `src/d3d11_hook.cpp` — DXGI/D3D11 vtable hook (Present/ResizeBuffers/Create*Shader/CreateTexture2D/Draw*)
  - `src/opengl_hook.cpp` — OpenGL IAT hook (wglSwapBuffers/glShaderSource; stage-aware GLSL substitution)
  - `src/vulkan_hook.cpp` — Vulkan IAT hook (vkGetDeviceProcAddr → vkCreateShaderModule/vkQueuePresentKHR/vkCreate*Pipelines)
  - `src/glsl_classify.cpp` — pure GLSL stage classifier + version-line extractor (unit-tested)
  - `src/iat_hook.cpp` — IAT patching utility (PE import table walk)
  - `src/shader_cache.cpp` — FNV-1a hash + disk cache
  - `src/shader_modifier.cpp` — shader capture + no-op compute replacement
  - `src/tweak_applier.cpp` — FPS cap (Present throttle) + render scale (ResizeBuffers)
  - `src/ipc_client.cpp` — named pipe client + hand-rolled JSON parser
  - `src/logger.cpp` — file logger for debugging
  - `tests/test_glsl_classify.cpp` — unit tests for the GLSL classifier

## Data storage

- Game library + profiles: `%AppData%\GameLagReducer\games.json` and `profiles.json`
- Hook log: `%AppData%\GameLagReducer\hook.log`
- Shader cache (Phase 4+): `%AppData%\GameLagReducer\shaders\`
  - `<hash>.bin` — original bytecode (DXBC / GLSL source / SPIR-V)
  - `<hash>.asm` — disassembled DXBC text (D3D11 only)
  - `<hash>.repl.bin` — user-provided replacement (optional; wins over built-in tweaks)

## References

This project draws on the techniques of:
- [ReShade](https://github.com/crosire/reshade) — DXGI hook pattern
- [3DMigoto](https://github.com/bo3b/3Dmigoto) — shader replacement flow

## License

MIT — see [LICENSE](LICENSE). This project has **no third-party dependencies** —
all hooks use native Windows APIs (vtable patching for D3D11, IAT patching for
OpenGL/Vulkan) and the standard library (`d3dcompiler.dll`, `QueryPerformanceCounter`,
`System.IO.Pipes`, `System.Text.Json`).
