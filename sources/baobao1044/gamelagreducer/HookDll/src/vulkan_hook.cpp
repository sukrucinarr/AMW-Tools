#include "vulkan_hook.h"
#include "iat_hook.h"
#include "logger.h"
#include "tweak_applier.h"
#include "shader_cache.h"

#include <windows.h>
#include <string>
#include <cstring>
#include <vector>
#include <atomic>

namespace hookdll {

// Vulkan calling-convention macros. On Windows x64 these resolve to
// __stdcall, which the x64 compiler treats as the default Microsoft x64 ABI
// (the attribute is effectively a no-op on x64). We define them here because
// we don't include vulkan.h (no Vulkan SDK on the build machine). Defining
// them as __stdcall keeps the source compatible if the SDK is later added.
#ifndef VKAPI_PTR
#define VKAPI_PTR __stdcall
#endif
#ifndef VKAPI_CALL
#define VKAPI_CALL VKAPI_PTR
#endif

// --- Minimal Vulkan type declarations (no Vulkan SDK header on this machine) ---
// We only need the types touched by the two functions we hook. Opaque handles
// are uint64_t (VK_DEFINE_HANDLE / VK_DEFINE_NON_DISPATCHABLE_HANDLE both
// resolve to 64-bit on x64). The ABI is stable per the Vulkan spec.

using VkDevice = uint64_t;        // dispatchable handle (pointer-sized)
using VkQueue = uint64_t;
using VkShaderModule = uint64_t;  // non-dispatchable (uint64_t on x64)
using VkResult = int32_t;

struct VkAllocationCallbacks;  // opaque, we never deref

struct VkShaderModuleCreateInfo {
    int32_t sType;              // VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO = 16
    const void* pNext;
    uint32_t flags;
    size_t codeSize;
    const uint32_t* pCode;      // SPIR-V bytecode
};

// --- Pipeline-create structs + shader stage bits (Phase 1: tess/GS strip + MSAA) ---
// Stage bit values per the Vulkan spec (VkShaderStageFlagBits). These were
// verified — note GEOMETRY=0x8, not 0x4 (a correction over an earlier draft).
static constexpr uint32_t VK_SHADER_STAGE_VERTEX_BIT              = 0x00000001;
static constexpr uint32_t VK_SHADER_STAGE_TESSELLATION_CONTROL_BIT   = 0x00000002;
static constexpr uint32_t VK_SHADER_STAGE_TESSELLATION_EVALUATION_BIT = 0x00000004;
static constexpr uint32_t VK_SHADER_STAGE_GEOMETRY_BIT           = 0x00000008;
static constexpr uint32_t VK_SHADER_STAGE_FRAGMENT_BIT           = 0x00000010;
static constexpr uint32_t VK_SAMPLE_COUNT_1_BIT                  = 1;

// VkPipelineShaderStageCreateInfo. We only read `stage`, `module`, `pName`,
// `pSpecializationInfo`; the rest is preserved verbatim when copying.
struct VkPipelineShaderStageCreateInfo {
    int32_t sType; const void* pNext; uint32_t flags; uint32_t stage;
    VkShaderModule module; const char* pName; const void* pSpecializationInfo;
};

struct VkPipelineMultisampleStateCreateInfo {
    int32_t sType; const void* pNext; uint32_t flags; uint32_t rasterizationSamples;
    uint32_t sampleShadingEnable; float minSampleShading; const uint32_t* pSampleMask;
    uint32_t alphaToCoverageEnable; uint32_t alphaToOneEnable;
};

// VkGraphicsPipelineCreateInfo. Only the fields we touch are named; the others
// (vertex input, IA, tess, viewport, raster, D/S, blend, dynamic, layout,
// renderPass, subpass, base pipeline) are carried through as opaque void*/scalars.
struct VkGraphicsPipelineCreateInfo {
    int32_t sType; const void* pNext; uint32_t flags; uint32_t stageCount;
    const VkPipelineShaderStageCreateInfo* pStages; const void* pVertexInputState;
    const void* pInputAssemblyState; const void* pTessellationState; const void* pViewportState;
    const void* pRasterizationState; const VkPipelineMultisampleStateCreateInfo* pMultisampleState;
    const void* pDepthStencilState; const void* pColorBlendState; const void* pDynamicState;
    uint64_t layout; uint64_t renderPass; uint32_t subpass; uint64_t basePipelineHandle; int32_t basePipelineIndex;
};

struct VkComputePipelineCreateInfo {
    int32_t sType; const void* pNext; uint32_t flags; VkPipelineShaderStageCreateInfo stage;
    uint64_t layout; uint64_t basePipelineHandle; int32_t basePipelineIndex;
};

using VkPipelineCache = uint64_t;
using VkPipeline = uint64_t;

// --- Function pointer types ---------------------------------------------------

// VKAPI_ATTR VkResult VKAPI_CALL vkCreateShaderModule(
//     VkDevice device, const VkShaderModuleCreateInfo* pCreateInfo,
//     const VkAllocationCallbacks* pAllocator, VkShaderModule* pShaderModule);
using VkCreateShaderModuleFn = VkResult(VKAPI_PTR*)(VkDevice,
    const VkShaderModuleCreateInfo*, const VkAllocationCallbacks*, VkShaderModule*);

// VKAPI_ATTR VkResult VKAPI_CALL vkCreateGraphicsPipelines(
//     VkDevice device, VkPipelineCache pipelineCache, uint32_t createInfoCount,
//     const VkGraphicsPipelineCreateInfo* pCreateInfos,
//     const VkAllocationCallbacks* pAllocator, VkPipeline* pPipelines);
using VkCreateGraphicsPipelinesFn = VkResult(VKAPI_PTR*)(VkDevice, VkPipelineCache, uint32_t,
    const VkGraphicsPipelineCreateInfo*, const VkAllocationCallbacks*, VkPipeline*);

// VKAPI_ATTR VkResult VKAPI_CALL vkCreateComputePipelines(... same shape ...);
using VkCreateComputePipelinesFn = VkResult(VKAPI_PTR*)(VkDevice, VkPipelineCache, uint32_t,
    const VkComputePipelineCreateInfo*, const VkAllocationCallbacks*, VkPipeline*);

// VKAPI_ATTR VkResult VKAPI_CALL vkQueuePresentKHR(
//     VkQueue queue, const VkPresentInfoKHR* pPresentInfo);
using VkQueuePresentKHRFn = VkResult(VKAPI_PTR*)(VkQueue, const void*);

// PFN_vkVoidFunction vkGetDeviceProcAddr(VkDevice device, const char* pName);
using VkGetDeviceProcAddrFn = void*(VKAPI_PTR*)(VkDevice, const char*);

// --- Originals -----------------------------------------------------------------

static VkGetDeviceProcAddrFn g_origGetDeviceProcAddr = nullptr;
static VkCreateShaderModuleFn g_origCreateShaderModule = nullptr;
static VkQueuePresentKHRFn g_origQueuePresentKHR = nullptr;
static VkCreateGraphicsPipelinesFn g_origCreateGraphicsPipelines = nullptr;
static VkCreateComputePipelinesFn g_origCreateComputePipelines = nullptr;
static bool g_installed = false;

// --- Trampolines ---------------------------------------------------------------

static VkResult VKAPI_PTR HookVkCreateShaderModule(VkDevice device,
    const VkShaderModuleCreateInfo* pCreateInfo,
    const VkAllocationCallbacks* pAllocator, VkShaderModule* pShaderModule) {
    // Capture SPIR-V bytecode. codeSize is in bytes; pCode is uint32_t*.
    if (pCreateInfo && pCreateInfo->pCode && pCreateInfo->codeSize > 0) {
        ShaderCache::SaveOriginal(pCreateInfo->pCode, pCreateInfo->codeSize);
    }
    return g_origCreateShaderModule(device, pCreateInfo, pAllocator, pShaderModule);
}

static VkResult VKAPI_PTR HookVkQueuePresentKHR(VkQueue queue, const void* pPresentInfo) {
    // FPS cap: same throttle as D3D11 Present / wglSwapBuffers.
    TweakApplier::ThrottleForFpsCap();
    return g_origQueuePresentKHR(queue, pPresentInfo);
}

// ---- Pipeline-create interception (Phase 1: strip tess/GS + force MSAA=1) ----
// We never touch SPIR-V here — we just drop tessellation-control/eval and
// geometry stages from the pStages array and set rasterizationSamples=1 on the
// multisample state. Per-call mutable copies keep the game's (likely const)
// input untouched. Fail-soft: any exception -> forward the original unchanged.
static VkResult VKAPI_PTR HookVkCreateGraphicsPipelines(VkDevice device,
    VkPipelineCache pipelineCache, uint32_t createInfoCount,
    const VkGraphicsPipelineCreateInfo* pCreateInfos,
    const VkAllocationCallbacks* pAllocator, VkPipeline* pPipelines) {
    if (!pCreateInfos || createInfoCount == 0) {
        return g_origCreateGraphicsPipelines(device, pipelineCache, createInfoCount,
            pCreateInfos, pAllocator, pPipelines);
    }
    Tweaks t = TweakApplier::GetTweaks();
    if (!t.disableTessellation && !t.disableGeometryShader && !t.msaaOff) {
        return g_origCreateGraphicsPipelines(device, pipelineCache, createInfoCount,
            pCreateInfos, pAllocator, pPipelines);
    }
    try {
        std::vector<VkGraphicsPipelineCreateInfo> cis(createInfoCount);
        // Per-pipeline stage buffer (only allocated if we strip stages) + ms copy.
        std::vector<std::vector<VkPipelineShaderStageCreateInfo>> stageBufs(createInfoCount);
        std::vector<VkPipelineMultisampleStateCreateInfo> msBufs(createInfoCount);
        bool anyStageStripped = false;
        bool anyMsaaForced = false;

        for (uint32_t i = 0; i < createInfoCount; ++i) {
            cis[i] = pCreateInfos[i];
            const auto& src = pCreateInfos[i];

            // Strip tessellation + geometry stages.
            if ((t.disableTessellation || t.disableGeometryShader) &&
                src.pStages && src.stageCount > 0) {
                for (uint32_t s = 0; s < src.stageCount; ++s) {
                    uint32_t st = src.pStages[s].stage;
                    if (t.disableTessellation &&
                        (st == VK_SHADER_STAGE_TESSELLATION_CONTROL_BIT ||
                         st == VK_SHADER_STAGE_TESSELLATION_EVALUATION_BIT)) {
                        continue;
                    }
                    if (t.disableGeometryShader && st == VK_SHADER_STAGE_GEOMETRY_BIT) {
                        continue;
                    }
                    stageBufs[i].push_back(src.pStages[s]);
                }
                // Only repoint if we actually kept a non-empty set; a pipeline
                // with all stages stripped would be invalid, so leave it alone
                // (the driver will reject it — same as the game's intent).
                if (!stageBufs[i].empty() && stageBufs[i].size() != src.stageCount) {
                    cis[i].pStages = stageBufs[i].data();
                    cis[i].stageCount = static_cast<uint32_t>(stageBufs[i].size());
                    anyStageStripped = true;
                }
            }

            // Force MSAA off.
            if (t.msaaOff && src.pMultisampleState) {
                msBufs[i] = *src.pMultisampleState;
                msBufs[i].rasterizationSamples = VK_SAMPLE_COUNT_1_BIT;
                cis[i].pMultisampleState = &msBufs[i];
                anyMsaaForced = true;
            }
        }

        if (anyStageStripped || anyMsaaForced) {
            static std::atomic<int> logged{0};
            if (logged.fetch_add(1) < 3) {
                char buf[128];
                std::snprintf(buf, sizeof(buf),
                    "[VK] vkCreateGraphicsPipelines patched (strip=%d msaa=%d)",
                    anyStageStripped ? 1 : 0, anyMsaaForced ? 1 : 0);
                IPC_LOG(buf);
            }
            return g_origCreateGraphicsPipelines(device, pipelineCache,
                createInfoCount, cis.data(), pAllocator, pPipelines);
        }
        // Nothing to patch (e.g. pipelines with no tess/GS and msaa already 1).
        return g_origCreateGraphicsPipelines(device, pipelineCache, createInfoCount,
            pCreateInfos, pAllocator, pPipelines);
    } catch (...) {
        // Fail soft: forward original, never crash the host.
        return g_origCreateGraphicsPipelines(device, pipelineCache, createInfoCount,
            pCreateInfos, pAllocator, pPipelines);
    }
}

// Compute pipelines: observe-only this round. Skipping compute safely requires
// knowing the engine's dependency on the pipeline (derivatives, etc.) and is
// deferred. We log the first few when skipComputeShaders is set so the user can
// see compute is happening; the actual skip is Phase 2 / future work.
static VkResult VKAPI_PTR HookVkCreateComputePipelines(VkDevice device,
    VkPipelineCache pipelineCache, uint32_t createInfoCount,
    const VkComputePipelineCreateInfo* pCreateInfos,
    const VkAllocationCallbacks* pAllocator, VkPipeline* pPipelines) {
    if (TweakApplier::GetTweaks().skipComputeShaders) {
        static std::atomic<int> logged{0};
        if (logged.fetch_add(1) < 3) {
            char buf[96];
            std::snprintf(buf, sizeof(buf),
                "[VK] vkCreateComputePipelines observed (count=%u)", createInfoCount);
            IPC_LOG(buf);
        }
    }
    return g_origCreateComputePipelines(device, pipelineCache, createInfoCount,
        pCreateInfos, pAllocator, pPipelines);
}

// vkGetDeviceProcAddr trampoline: intercept the lookup for the two functions
// we care about, return our trampoline; delegate everything else to the
// loader's original.
static void* VKAPI_PTR HookVkGetDeviceProcAddr(VkDevice device, const char* pName) {
    if (pName) {
        if (strcmp(pName, "vkCreateShaderModule") == 0) {
            if (!g_origCreateShaderModule) {
                g_origCreateShaderModule = reinterpret_cast<VkCreateShaderModuleFn>(
                    g_origGetDeviceProcAddr(device, pName));
            }
            return reinterpret_cast<void*>(&HookVkCreateShaderModule);
        }
        if (strcmp(pName, "vkQueuePresentKHR") == 0) {
            if (!g_origQueuePresentKHR) {
                g_origQueuePresentKHR = reinterpret_cast<VkQueuePresentKHRFn>(
                    g_origGetDeviceProcAddr(device, pName));
            }
            return reinterpret_cast<void*>(&HookVkQueuePresentKHR);
        }
        if (strcmp(pName, "vkCreateGraphicsPipelines") == 0) {
            if (!g_origCreateGraphicsPipelines) {
                g_origCreateGraphicsPipelines = reinterpret_cast<VkCreateGraphicsPipelinesFn>(
                    g_origGetDeviceProcAddr(device, pName));
            }
            return reinterpret_cast<void*>(&HookVkCreateGraphicsPipelines);
        }
        if (strcmp(pName, "vkCreateComputePipelines") == 0) {
            if (!g_origCreateComputePipelines) {
                g_origCreateComputePipelines = reinterpret_cast<VkCreateComputePipelinesFn>(
                    g_origGetDeviceProcAddr(device, pName));
            }
            return reinterpret_cast<void*>(&HookVkCreateComputePipelines);
        }
    }
    return g_origGetDeviceProcAddr(device, pName);
}

// --- Install / Uninstall -------------------------------------------------------

bool VulkanHook::Install() {
    if (g_installed) return true;

    HMODULE host = GetModuleHandleW(nullptr);
    if (!host) {
        HOOK_LOG("VulkanHook: cannot get host EXE handle.");
        return false;
    }

    bool ok = IatHook::Install(host, "vulkan-1.dll", "vkGetDeviceProcAddr",
        reinterpret_cast<void*>(&HookVkGetDeviceProcAddr),
        reinterpret_cast<void**>(&g_origGetDeviceProcAddr));

    if (ok) {
        g_installed = true;
        HOOK_LOG("VulkanHook: installed (vkGetDeviceProcAddr intercepted).");
    } else {
        HOOK_LOG("VulkanHook: no vulkan-1.dll import found (game may not use Vulkan).");
    }
    return ok;
}

void VulkanHook::Uninstall() {
    if (!g_installed) return;
    HMODULE host = GetModuleHandleW(nullptr);
    if (host) {
        IatHook::Remove(host, "vulkan-1.dll", "vkGetDeviceProcAddr",
            reinterpret_cast<void*>(g_origGetDeviceProcAddr));
    }
    g_origGetDeviceProcAddr = nullptr;
    g_origCreateShaderModule = nullptr;
    g_origQueuePresentKHR = nullptr;
    g_origCreateGraphicsPipelines = nullptr;
    g_origCreateComputePipelines = nullptr;
    g_installed = false;
}

}  // namespace hookdll
