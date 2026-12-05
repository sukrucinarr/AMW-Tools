#include "tweak_applier.h"
#include "logger.h"
#include "ipc_client.h"

#include <windows.h>
#include <emmintrin.h>  // _mm_pause
#include <cstdio>
#include <mutex>
#include <atomic>

namespace hookdll {

// ---- State ----
static std::mutex g_mtx;
static Tweaks g_tweaks{};

// High-resolution timer for FPS cap. Initialized once.
static LARGE_INTEGER g_freq{0};
static LARGE_INTEGER g_lastPresent{0};
static bool g_timerInit = false;

static void EnsureTimer() {
    if (!g_timerInit) {
        QueryPerformanceFrequency(&g_freq);
        QueryPerformanceCounter(&g_lastPresent);
        g_timerInit = true;
    }
}

// ---- Public API ----

void TweakApplier::SetTweaks(const Tweaks& tweaks) {
    std::lock_guard<std::mutex> lock(g_mtx);
    g_tweaks = tweaks;
    char buf[256];
    std::snprintf(buf, sizeof(buf),
        "TweakApplier: tweaks set (fpsCap=%d, renderScaleMode=%d, renderScale=%.3f)",
        tweaks.fpsCap, tweaks.renderScaleMode, tweaks.renderScale);
    HOOK_LOG(buf);
    IPC_LOG(buf);
}

Tweaks TweakApplier::GetTweaks() {
    std::lock_guard<std::mutex> lock(g_mtx);
    return g_tweaks;
}

void TweakApplier::ThrottleForFpsCap() {
    Tweaks t = GetTweaks();
    if (t.fpsCap <= 0) return;  // uncapped

    EnsureTimer();
    if (g_freq.QuadPart == 0) return;

    // Target frame time in counts. e.g. 60fps → 1/60s.
    double targetSeconds = 1.0 / (double)t.fpsCap;
    LONGLONG targetCounts = (LONGLONG)(targetSeconds * (double)g_freq.QuadPart);

    LARGE_INTEGER now;
    QueryPerformanceCounter(&now);

    LONGLONG elapsed = now.QuadPart - g_lastPresent.QuadPart;
    if (elapsed < targetCounts) {
        // We're ahead of schedule — wait the remaining time.
        LONGLONG remaining = targetCounts - elapsed;

        // Coarse sleep first (1ms granularity, leaves the CPU mostly idle),
        // then spin the last ~0.5ms for accuracy. Sleep(0) yields; Sleep(1) is
        // ~15.6ms on Windows by default but we only use it when remaining is
        // large enough to be worth it.
        double remainingMs = (double)remaining * 1000.0 / (double)g_freq.QuadPart;
        if (remainingMs > 2.0) {
            // Sleep in 1ms chunks minus a safety margin for the spin phase.
            DWORD sleepMs = (DWORD)(remainingMs - 1.0);
            if (sleepMs > 0) Sleep(sleepMs);
        }
        // Spin-wait the final fraction for sub-ms accuracy.
        while (true) {
            QueryPerformanceCounter(&now);
            if (now.QuadPart - g_lastPresent.QuadPart >= targetCounts) break;
            _mm_pause();  // hint to CPU that we're in a spin loop
        }
    }

    // Update the timestamp for the next frame. We anchor on the previous
    // timestamp (not "now") so that a long frame doesn't shift the cadence —
    // this keeps the cap stable under variable frame times.
    QueryPerformanceCounter(&now);
    g_lastPresent.QuadPart = now.QuadPart;
}

void TweakApplier::ApplyRenderScale(UINT& Width, UINT& Height) {
    Tweaks t = GetTweaks();
    if (t.renderScaleMode == 0) return;  // Off

    UINT origW = Width;
    UINT origH = Height;

    if (t.renderScaleMode == 1) {
        // Scale factor (e.g. 0.75 → 75% of native).
        if (t.renderScale <= 0.0 || t.renderScale >= 1.0) return;  // no-op / invalid
        Width = (UINT)((double)Width * t.renderScale);
        Height = (UINT)((double)Height * t.renderScale);
    } else if (t.renderScaleMode == 2) {
        // Custom resolution.
        if (t.customWidth <= 0 || t.customHeight <= 0) return;
        Width = (UINT)t.customWidth;
        Height = (UINT)t.customHeight;
    }

    // Clamp to at least 1x1 to avoid degenerate swapchains.
    if (Width < 1) Width = 1;
    if (Height < 1) Height = 1;

    if (Width != origW || Height != origH) {
        static std::atomic<int> logged{0};
        if (logged++ < 5) {
            char buf[160];
            std::snprintf(buf, sizeof(buf),
                "[Tweak] ResizeBuffers: %ux%u → %ux%u", origW, origH, Width, Height);
            IPC_LOG(buf);
        }
    }
}

}  // namespace hookdll
