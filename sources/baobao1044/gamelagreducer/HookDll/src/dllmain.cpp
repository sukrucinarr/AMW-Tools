#include <windows.h>
#include <thread>
#include "logger.h"
#include "ipc_client.h"
#include "d3d11_hook.h"
#include "opengl_hook.h"
#include "vulkan_hook.h"
#include "shader_modifier.h"
#include "tweak_applier.h"

/// Background worker thread: connects to the Launcher IPC, waits for the profile,
/// then installs D3D11 hooks. Phase 4+ will apply the profile to installed hooks.
static void IpcWorkerThread() {
    HOOK_LOG("IPC worker: connecting to Launcher...");
    if (!hookdll::IpcClient::Connect(5000)) {
        HOOK_LOG("IPC worker: could not connect — running without profile (no tweaks).");
        return;
    }

    hookdll::Tweaks tweaks;
    if (hookdll::IpcClient::WaitForProfile(tweaks, 10000)) {
        HOOK_LOG("IPC worker: profile received and parsed.");
        IPC_LOG("HookDll attached and profile received.");
        hookdll::IpcClient::SendAck("profile");

        // Phase 4/5: hand the profile to the shader modifier and the tweak
        // applier before installing hooks, so the first hook call already
        // sees the active tweaks.
        hookdll::ShaderModifier::SetTweaks(tweaks);
        hookdll::TweakApplier::SetTweaks(tweaks);

        if (hookdll::D3D11Hook::Install()) {
            HOOK_LOG("D3D11 hooks installed.");
        } else {
            HOOK_LOG("D3D11 hook install failed — game may not use D3D11.");
        }

        // Phase 6: also attempt OpenGL and Vulkan hooks. A game uses exactly
        // one graphics API, so at most one of {D3D11, OpenGL, Vulkan} will
        // install successfully; the others log "no import found" and return
        // false. All three are attempted unconditionally — cheap and safe.
        if (hookdll::OpenGLHook::Install()) {
            HOOK_LOG("OpenGL hooks installed.");
        }
        if (hookdll::VulkanHook::Install()) {
            HOOK_LOG("Vulkan hooks installed.");
        }
    } else {
        HOOK_LOG("IPC worker: no profile received (timeout). Running idle.");
    }

    // Keep the IPC connection alive so the Launcher can detect when we exit.
    // The connection closes automatically when the process exits.
}

/// DLL entry point. Called when the DLL is loaded via LoadLibrary (injection).
/// Phase 2: connect IPC + receive profile in a background thread.
BOOL APIENTRY DllMain(HMODULE hModule, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hModule);
        HOOK_LOG("=== HookDll attached to process ===");
        HOOK_LOG_HEX("Module handle", hModule);

        // Spawn the IPC worker thread. We must NOT block in DllMain.
        // The thread connects to the Launcher pipe and waits for the profile.
        std::thread(IpcWorkerThread).detach();
    } else if (reason == DLL_PROCESS_DETACH) {
        HOOK_LOG("=== HookDll detaching ===");
        hookdll::D3D11Hook::Uninstall();
        hookdll::OpenGLHook::Uninstall();
        hookdll::VulkanHook::Uninstall();
        hookdll::IpcClient::Disconnect();
    }
    return TRUE;
}
