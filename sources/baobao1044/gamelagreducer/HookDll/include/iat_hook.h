#pragma once

#include <windows.h>

namespace hookdll {

/// IAT (Import Address Table) hooking utility.
///
/// Unlike COM vtable hooking (used for D3D11 in Phase 3), OpenGL and Vulkan
/// expose free functions via DLL exports. The cleanest dependency-free way to
/// intercept them is to patch the host module's IAT: each imported function
/// has a slot in the IAT that the loader fills with the resolved address. We
/// overwrite that slot with our trampoline.
///
/// Limitations (honest scope, Ponytail):
///   - Only catches calls that go through the import table. If the game calls
///     GetProcAddress("wglSwapBuffers") at runtime and invokes the result
///     directly, the hook is bypassed. This is rare for wglSwapBuffers (games
///     usually import it statically) but possible.
///   - Patches only the host EXE's IAT by default. DLL-loaded imports are not
///     patched. Sufficient for the common case.
///
/// For the common case (statically imported wglSwapBuffers / vulkan-1.dll),
/// IAT hooking is ~30 lines, no dependency, and safe (no code bytes modified).
class IatHook {
public:
    /// Patches the IAT of `module` so that imports of `importDll` (e.g.
    /// "gdi32.dll") for function `funcName` (e.g. "wglSwapBuffers") are
    /// redirected to `newFn`. Saves the original to *originalOut.
    /// Returns true on success.
    static bool Install(HMODULE module, const char* importDll,
        const char* funcName, void* newFn, void** originalOut);

    /// Restores the original IAT entry. Safe to call even if Install failed.
    static void Remove(HMODULE module, const char* importDll,
        const char* funcName, void* original);
};

}  // namespace hookdll
