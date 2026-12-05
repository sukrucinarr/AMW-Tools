#pragma once

#include <windows.h>
#include "ipc_client.h"  // for Tweaks

namespace hookdll {

/// Applies runtime tweaks that don't involve shader bytecode editing.
/// Phase 5 implements:
///   - FPS cap: throttle Present() to a target frame time.
///   - Render scale: shrink the backbuffer in ResizeBuffers().
///
/// Both tweaks use only native Win32 timing (QueryPerformanceCounter) and
/// arithmetic — no dependencies. The Tweaks struct is shared with
/// ShaderModifier (set once via SetTweaks in dllmain).
///
/// Thread-safety: SetTweaks copies under a mutex; the per-frame reads in
/// Present/ResizeBuffers take the same mutex. The lock is held for a few
/// nanoseconds (POD copy), so contention with the render thread is negligible.
class TweakApplier {
public:
    /// Sets the active tweak profile. Called once from dllmain after IPC.
    static void SetTweaks(const Tweaks& tweaks);

    /// Returns a snapshot of the active tweaks. Called from hook trampolines.
    static Tweaks GetTweaks();

    /// Called at the top of HookPresent. If fpsCap > 0, sleeps/spins until the
    /// target frame time has elapsed since the last Present, then returns.
    /// SyncInterval and Flags are unchanged — we only throttle timing.
    static void ThrottleForFpsCap();

    /// Called from HookResizeBuffers. If renderScaleMode != Off, rewrites
    /// Width/Height in place before the original ResizeBuffers is called.
    /// The game's own backbuffer is created smaller; the swapchain's
    /// DXGI_SCALING behavior upscales to the window on Present.
    static void ApplyRenderScale(UINT& Width, UINT& Height);
};

}  // namespace hookdll
