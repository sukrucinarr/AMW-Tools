#pragma once

#include <windows.h>

namespace hookdll {

/// OpenGL hook (Phase 6).
///
/// OpenGL on Windows exposes two functions we care about:
///   - wglSwapBuffers (gdi32.dll): the per-frame present. We throttle it for
///     FPS cap (exactly like D3D11's IDXGISwapChain::Present) and, when msaaOff
///     is set, call glDisable(GL_MULTISAMPLE) each frame.
///   - glShaderSource (opengl32.dll): the GLSL source upload. We capture the
///     original source (lossless) and, when the matching tweak is on, substitute
///     a flat fragment shader (SimplifyPixelShaders) or a no-op compute shader
///     (SkipComputeShaders). Vertex shaders are never substituted (keep
///     silhouette). Stage detection is done by ClassifyGlsl (see glsl_classify.h).
///
/// Both are free exported functions (not COM vtables), so we use IAT hooking
/// (see iat_hook.h) instead of vtable patching. This is dependency-free and
/// safe: we only rewrite an IAT slot, never the function body.
///
/// Scope:
///   - FPS cap via wglSwapBuffers throttle: reuses TweakApplier.
///   - GLSL capture via glShaderSource: reuses ShaderCache (saves source text).
///   - GLSL modification: flat fragment + no-op compute substitution (MaxFPS
///     Flat). Vertex shaders are intentionally left untouched.
///   - MSAA off: glDisable(GL_MULTISAMPLE) when msaaOff is set.
class OpenGLHook {
public:
    /// Patches the host EXE's IAT for gdi32!wglSwapBuffers and
    /// opengl32!glShaderSource. Idempotent: calling twice is safe.
    /// Returns true if at least one hook was installed.
    static bool Install();

    /// Restores the original IAT entries. Called on DLL unload.
    static void Uninstall();
};

}  // namespace hookdll
