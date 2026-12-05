#include "opengl_hook.h"
#include "iat_hook.h"
#include "logger.h"
#include "tweak_applier.h"
#include "shader_cache.h"
#include "glsl_classify.h"

#include <windows.h>
#include <string>
#include <atomic>

namespace hookdll {

// --- Function pointer types for the hooked OpenGL entry points ----------------

// BOOL wglSwapBuffers(HDC hdc);
using WglSwapBuffersFn = BOOL(WINAPI*)(HDC);

// void glShaderSource(GLuint shader, GLsizei count,
//                      const GLchar* const* string, const GLint* length);
// GL types are fixed-width in gl.h, but we avoid pulling gl.h here to keep the
// translation unit lean — the ABI is stable (int/unsigned int/char**).
using GlShaderSourceFn = void(APIENTRY*)(unsigned int, int, const char* const*, const int*);

// void glDisable(GLenum cap); resolved lazily from opengl32.dll (GL_MULTISAMPLE=0x809D).
using GlDisableFn = void(APIENTRY*)(unsigned int);

// --- Originals (filled by Install, restored by Uninstall) ---------------------

static WglSwapBuffersFn g_origWglSwapBuffers = nullptr;
static GlShaderSourceFn g_origGlShaderSource = nullptr;
static GlDisableFn g_glDisable = nullptr;  // resolved lazily on first use
static std::atomic<bool> g_msaaLogged{false};
static bool g_installed = false;

// --- Trampolines ---------------------------------------------------------------

static BOOL WINAPI HookWglSwapBuffers(HDC hdc) {
    // MSAA off: re-assert each frame (cheap). glDisable is resolved lazily; the
    // GL_MULTISAMPLE enum (0x809D) is defined locally to avoid pulling gl.h.
    if (TweakApplier::GetTweaks().msaaOff) {
        if (!g_glDisable) {
            HMODULE gl = GetModuleHandleA("opengl32.dll");
            if (gl) g_glDisable = reinterpret_cast<GlDisableFn>(GetProcAddress(gl, "glDisable"));
        }
        if (g_glDisable) {
            g_glDisable(0x809D);  // GL_MULTISAMPLE
            if (!g_msaaLogged.exchange(true)) IPC_LOG("[GL] glDisable(GL_MULTISAMPLE) per-frame");
        }
    }

    // FPS cap: same throttle as D3D11 Present. No-op when fpsCap == 0.
    TweakApplier::ThrottleForFpsCap();
    return g_origWglSwapBuffers(hdc);
}

static void APIENTRY HookGlShaderSource(unsigned int shader, int count,
    const char* const* strings, const int* lengths) {
    // Concatenate the (count) source strings. Lengths may be nullptr (then each
    // string is NUL-terminated). We always capture the ORIGINAL combined source
    // before any substitution so the cache is lossless.
    std::string combined;
    if (strings && count > 0) {
        for (int i = 0; i < count; ++i) {
            if (lengths && lengths[i] >= 0) {
                combined.append(strings[i], static_cast<size_t>(lengths[i]));
            } else if (strings[i]) {
                combined.append(strings[i]);
            }
        }
    }
    if (!combined.empty()) {
        ShaderCache::SaveOriginal(combined.data(), combined.size());
    }

    // Stage-aware substitution. We never replace vertex shaders (keep
    // silhouette). Fragment -> flat color; compute -> no-op.
    Tweaks t = TweakApplier::GetTweaks();
    GlslStage stage = combined.empty() ? GlslStage::Unknown : ClassifyGlsl(combined);
    std::string ver = ExtractVersionLine(combined);
    std::string repl;
    if (stage == GlslStage::Fragment && t.simplifyPixelShaders) {
        repl = (ver.empty() ? "#version 330 core\n" : ver) +
            "out vec4 fragColor;\n"
            "void main(){ fragColor = vec4(0.35, 0.35, 0.35, 1.0); }\n";
    } else if (stage == GlslStage::Compute && t.skipComputeShaders) {
        repl = (ver.empty() ? "#version 430 core\n" : ver) +
            "layout(local_size_x = 1, local_size_y = 1, local_size_z = 1) in;\n"
            "void main(){}\n";
    }

    if (!repl.empty()) {
        const char* ptrs[1] = { repl.c_str() };
        int lens[1] = { static_cast<int>(repl.size()) };
        static std::atomic<int> logged{0};
        if (logged.fetch_add(1) < 5) {
            const char* which = (stage == GlslStage::Fragment) ? "flat" : "no-op compute";
            char buf[96];
            std::snprintf(buf, sizeof(buf), "[GL] glShaderSource substituted (%s)", which);
            IPC_LOG(buf);
        }
        g_origGlShaderSource(shader, 1, ptrs, lens);
        return;
    }

    // No substitution (vertex / unknown / tweak off): forward original strings.
    g_origGlShaderSource(shader, count, strings, lengths);
}

// --- Install / Uninstall -------------------------------------------------------

bool OpenGLHook::Install() {
    if (g_installed) return true;

    HMODULE host = GetModuleHandleW(nullptr);  // host EXE
    if (!host) {
        HOOK_LOG("OpenGLHook: cannot get host EXE handle.");
        return false;
    }

    bool ok = false;
    ok |= IatHook::Install(host, "gdi32.dll", "wglSwapBuffers",
        reinterpret_cast<void*>(&HookWglSwapBuffers),
        reinterpret_cast<void**>(&g_origWglSwapBuffers));
    ok |= IatHook::Install(host, "opengl32.dll", "glShaderSource",
        reinterpret_cast<void*>(&HookGlShaderSource),
        reinterpret_cast<void**>(&g_origGlShaderSource));

    if (ok) {
        g_installed = true;
        HOOK_LOG("OpenGLHook: installed.");
    } else {
        HOOK_LOG("OpenGLHook: no OpenGL imports found (game may not use OpenGL).");
    }
    return ok;
}

void OpenGLHook::Uninstall() {
    if (!g_installed) return;
    HMODULE host = GetModuleHandleW(nullptr);
    if (host) {
        IatHook::Remove(host, "gdi32.dll", "wglSwapBuffers",
            reinterpret_cast<void*>(g_origWglSwapBuffers));
        IatHook::Remove(host, "opengl32.dll", "glShaderSource",
            reinterpret_cast<void*>(g_origGlShaderSource));
    }
    g_origWglSwapBuffers = nullptr;
    g_origGlShaderSource = nullptr;
    g_installed = false;
}

}  // namespace hookdll
