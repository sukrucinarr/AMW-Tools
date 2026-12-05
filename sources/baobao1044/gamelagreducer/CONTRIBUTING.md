# Contributing to Game Lag Reducer

Thanks for your interest in improving Game Lag Reducer! This is a small open-source
project — contributions of all sizes are welcome.

## Project layout

```
Launcher/            — WPF .NET 8 (C#) app: UI, game library, profiles, injection, IPC
Launcher.SmokeTests/ — .NET 8 console: regression test for preset seeding + Tweaks round-trip
HookDll/             — C++20 native DLL: graphics hooks, shader capture, tweaks
HookDll/tests/       — unit tests (no GPU): test_glsl_classify.cpp
docs/superpowers/    — design specs + implementation plans
tools/               — build helpers (gen_icon.py regenerates the app icon)
```

The two halves communicate over a named pipe (`GameLagReducer_IPC`) with a
line-based JSON protocol. See `Launcher/Services/IpcServer.cs` and
`HookDll/src/ipc_client.cpp` for the wire format.

## Build

### Launcher (C#)
```bash
cd Launcher
dotnet build
dotnet run
```
Requires the **.NET 8 SDK**. The app runs as administrator (the manifest
requests it — needed for `CreateRemoteThread` injection).

### HookDll (C++)
```bash
cd HookDll
cmake -B build -A x64
cmake --build build --config Release
```
Requires **CMake 3.20+** and a **C++20 compiler** (MSVC recommended). The
DLL is output to `Launcher/bin/HookDll/Release/HookDll.dll` so the Launcher
finds it automatically.

## Design principles

This project follows a minimalist ("Ponytail") philosophy:

1. **YAGNI first** — don't add features nobody asked for. Defer until needed.
2. **Reuse before writing** — check the existing codebase before adding new code.
3. **Standard library / native platform before dependencies** — use Windows APIs
   (`d3dcompiler.dll`, `QueryPerformanceCounter`, `System.IO.Pipes`,
   `System.Text.Json`) instead of pulling in packages.
4. **No new dependencies without strong justification.** The project currently
   has **zero** third-party dependencies. Keep it that way if possible.
5. **Minimal code** — the best code is the code that never gets written. Cut
   wrappers, boilerplate, and gold-plating. But **never** cut error handling,
   validation, or security.

When proposing a change, explain which rung of this ladder you stopped at and why.

## Hooking techniques (for HookDll contributors)

- **D3D11**: vtable patching. COM vtables are process-global, so patching a
  dummy device's vtable affects all instances. See `src/d3d11_hook.cpp`.
  Vtable indices are verified against `d3d11.h` in the Windows SDK — see the
  comments in `Install()` for the exact layout.
- **OpenGL / Vulkan**: IAT patching. These are free exported functions (not COM),
  so we walk the host EXE's PE import table and overwrite the IAT slot. See
  `src/iat_hook.cpp`. Limitation: only catches statically-imported functions.
- **D3D11 draw-call cull**: `ID3D11DeviceContext` draw methods are vtable-hooked
  for the experimental small-draw cull. ⚠️ These indices are **non-contiguous**:
  `DrawIndexed=12, Draw=13, DrawIndexedInstanced=20, DrawInstanced=21,
  DrawAuto=38, DrawIndexedInstancedIndirect=39, DrawInstancedIndirect=40`
  (verified against `d3d11.h` 10.0.26100.0). If you touch these, **re-verify
  against the installed SDK header** before changing the index numbers — a
  contiguous assumption will silently hook the wrong methods.

## IPC protocol (keep in sync!)

The pipe name and Tweaks struct fields must match between C# and C++:

- **Pipe name**: `GameLagReducer_IPC` (`Launcher/Services/IpcServer.cs` ↔ `HookDll/src/ipc_client.cpp`)
- **Tweaks fields**: `Launcher/Models/Tweaks.cs` ↔ `HookDll/include/ipc_client.h`

If you add a tweak knob, update **both** sides and the hand-rolled JSON parser
in `ipc_client.cpp` (no JSON library — by design, currently ~16 fields). Also
add a C# unit assertion in `Launcher.SmokeTests/Program.cs` if it should be
preset-exercised, and a `glsl_classify`-style pure test in `HookDll/tests/`
where possible.

## Shader cache

Captured shaders live in `%AppData%\GameLagReducer\shaders\`:
- `<hash>.bin` — original bytecode (FNV-1a 64-bit hash of the bytecode)
- `<hash>.asm` — disassembled DXBC text (D3D11 only, via `D3DDisassemble`)
- `<hash>.repl.bin` — user-provided replacement (optional; wins over built-in tweaks)

To test shader replacement: launch a game, find the captured `.bin`, disassemble
it externally, modify, recompile to bytecode, save as `<hash>.repl.bin`, relaunch.

## Anti-cheat

**Injecting into games with anti-cheat can cause permanent bans.** The launcher
warns users, but contributors must not add features that bypass anti-cheat
detection or hide injection. The goal is a transparent, user-consented tool.

## Pull requests

1. Keep PRs focused — one feature or fix per PR.
2. Test on at least one real game (a simple Unity/Unreal title is fine).
3. Don't introduce new third-party dependencies without discussion.
4. Update `README.md` and this file if you change the architecture or protocol.

## License

By contributing, you agree your contributions are licensed under the project's
MIT license (see [LICENSE](LICENSE)).
