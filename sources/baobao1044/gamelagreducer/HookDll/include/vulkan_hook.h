#pragma once

#include <windows.h>
#include <cstdint>

namespace hookdll {

/// Vulkan hook (Phase 6).
///
/// Vulkan loading is two-level: the loader (vulkan-1.dll) exports
/// vkGetInstanceProcAddr / vkGetDeviceProcAddr, and games resolve every other
/// function through those. So IAT-patching vkCreateShaderModule directly almost
/// never fires (games don't statically import it). Instead we IAT-hook
/// vkGetDeviceProcAddr and intercept the lookup for vkCreateShaderModule and
/// vkQueuePresentKHR, returning our trampolines.
///
/// Ponytail scope:
///   - FPS cap via vkQueuePresentKHR throttle: reuses TweakApplier.
///   - SPIR-V capture via vkCreateShaderModule: reuses ShaderCache (saves the
///     raw SPIR-V bytecode; .asm disasm is deferred — would need SPIRV-Tools,
///     a heavy dependency, YAGNI for Phase 6).
///   - Pipeline patching (Phase 1, MaxFPS Flat): intercept
///     vkCreateGraphicsPipelines to strip tessellation + geometry stages
///     (disableTessellation / disableGeometryShader) and force
///     rasterizationSamples=1 (msaaOff). No SPIR-V editing required.
///   - SPIR-V modification (Phase 2): deferred — SPIRV-Tools is a large dep.
///
/// Vulkan types are declared inline (no Vulkan SDK header on the build
/// machine). The ABI is stable and documented in the Vulkan spec.
class VulkanHook {
public:
    /// Patches the host EXE's IAT for vulkan-1!vkGetDeviceProcAddr. Idempotent.
    /// Returns true if the hook was installed (false if the game doesn't use
    /// Vulkan or imports the loader dynamically).
    static bool Install();

    /// Restores the original IAT entry. Called on DLL unload.
    static void Uninstall();
};

}  // namespace hookdll
