#include "d3d11_hook.h"
#include "logger.h"
#include "ipc_client.h"
#include "shader_modifier.h"
#include "tweak_applier.h"

#include <windows.h>
#include <dxgi.h>
#include <d3d11.h>
#include <d3dcompiler.h>
#include <cstdio>
#include <atomic>
#include <mutex>

#pragma comment(lib, "dxgi.lib")
#pragma comment(lib, "d3d11.lib")
#pragma comment(lib, "d3dcompiler.lib")

namespace hookdll {

// ---- Hook state ----
static std::atomic<bool> g_installed{false};
static std::mutex g_hookMtx;

// Original vtable entries (saved before patching, used to forward calls).
static IDXGISwapChain_Present_fn        g_origPresent = nullptr;
static IDXGISwapChain_ResizeBuffers_fn   g_origResizeBuffers = nullptr;
static ID3D11Device_CreateVertexShader_fn g_origCreateVertexShader = nullptr;
static ID3D11Device_CreatePixelShader_fn  g_origCreatePixelShader = nullptr;
static ID3D11Device_CreateComputeShader_fn g_origCreateComputeShader = nullptr;
static ID3D11Device_CreateHullShader_fn   g_origCreateHullShader = nullptr;
static ID3D11Device_CreateDomainShader_fn g_origCreateDomainShader = nullptr;
static ID3D11Device_CreateSamplerState_fn g_origCreateSamplerState = nullptr;
static ID3D11Device_CreateGeometryShader_fn g_origCreateGeometryShader = nullptr;
static ID3D11Device_CreateGeometryShaderWithStreamOutput_fn g_origCreateGSWithSO = nullptr;
static ID3D11Device_CreateTexture2D_fn g_origCreateTexture2D = nullptr;

// ---- Trampolines ----

HRESULT STDMETHODCALLTYPE HookPresent(IDXGISwapChain* This, UINT SyncInterval, UINT Flags) {
    // Phase 5: FPS cap (throttle before presenting).
    TweakApplier::ThrottleForFpsCap();

    // Log every Nth frame to avoid spamming the log.
    static std::atomic<uint64_t> frameCount{0};
    uint64_t n = ++frameCount;
    if (n == 1 || (n % 600) == 0) {  // log first frame + every 600th (~10s @ 60fps)
        char buf[128];
        std::snprintf(buf, sizeof(buf), "[D3D11] Present frame #%llu", (unsigned long long)n);
        IPC_LOG(buf);
    }
    return g_origPresent(This, SyncInterval, Flags);
}

HRESULT STDMETHODCALLTYPE HookResizeBuffers(IDXGISwapChain* This, UINT BufferCount,
    UINT Width, UINT Height, DXGI_FORMAT NewFormat, UINT SwapChainFlags) {
    // Phase 5: render scale (shrink backbuffer before the swapchain resizes).
    TweakApplier::ApplyRenderScale(Width, Height);
    return g_origResizeBuffers(This, BufferCount, Width, Height, NewFormat, SwapChainFlags);
}

HRESULT STDMETHODCALLTYPE HookCreateVertexShader(ID3D11Device* This,
    const void* pShaderBytecode, SIZE_T BytecodeLength,
    ID3D11ClassLinkage* pClassLinkage, ID3D11VertexShader** ppVertexShader) {
    // Phase 4: capture + cache + (optionally) replace bytecode.
    auto ps = ShaderModifier::Process(ShaderStage::Vertex, pShaderBytecode, BytecodeLength);
    static std::atomic<int> count{0};
    int c = ++count;
    if (c <= 3 || ps.modified) {
        char buf[200];
        std::snprintf(buf, sizeof(buf),
            "[D3D11] CreateVertexShader #%d (size=%zu, hash=%016llx, mod=%d)",
            c, BytecodeLength, (unsigned long long)ps.originalHash, ps.modified ? 1 : 0);
        IPC_LOG(buf);
    }
    return g_origCreateVertexShader(This, ps.bytecode, ps.bytecodeLength, pClassLinkage, ppVertexShader);
}

HRESULT STDMETHODCALLTYPE HookCreatePixelShader(ID3D11Device* This,
    const void* pShaderBytecode, SIZE_T BytecodeLength,
    ID3D11ClassLinkage* pClassLinkage, ID3D11PixelShader** ppPixelShader) {
    auto ps = ShaderModifier::Process(ShaderStage::Pixel, pShaderBytecode, BytecodeLength);
    static std::atomic<int> count{0};
    int c = ++count;
    if (c <= 3 || ps.modified) {
        char buf[200];
        std::snprintf(buf, sizeof(buf),
            "[D3D11] CreatePixelShader #%d (size=%zu, hash=%016llx, mod=%d)",
            c, BytecodeLength, (unsigned long long)ps.originalHash, ps.modified ? 1 : 0);
        IPC_LOG(buf);
    }
    return g_origCreatePixelShader(This, ps.bytecode, ps.bytecodeLength, pClassLinkage, ppPixelShader);
}

HRESULT STDMETHODCALLTYPE HookCreateComputeShader(ID3D11Device* This,
    const void* pShaderBytecode, SIZE_T BytecodeLength,
    ID3D11ClassLinkage* pClassLinkage, ID3D11ComputeShader** ppComputeShader) {
    auto ps = ShaderModifier::Process(ShaderStage::Compute, pShaderBytecode, BytecodeLength);
    static std::atomic<int> count{0};
    int c = ++count;
    if (c <= 3 || ps.modified) {
        char buf[200];
        std::snprintf(buf, sizeof(buf),
            "[D3D11] CreateComputeShader #%d (size=%zu, hash=%016llx, mod=%d)",
            c, BytecodeLength, (unsigned long long)ps.originalHash, ps.modified ? 1 : 0);
        IPC_LOG(buf);
    }
    return g_origCreateComputeShader(This, ps.bytecode, ps.bytecodeLength, pClassLinkage, ppComputeShader);
}

// ---- Tessellation disable ----
// Returning E_FAIL from CreateHullShader/CreateDomainShader makes the game skip
// its tessellated path and fall back to the simpler vertex-shader path. Most
// engines handle this gracefully (tessellation is optional). This is a big GPU
// win on high-poly terrain/character meshes.
HRESULT STDMETHODCALLTYPE HookCreateHullShader(ID3D11Device* This,
    const void* pShaderBytecode, SIZE_T BytecodeLength,
    ID3D11ClassLinkage* pClassLinkage, ID3D11HullShader** ppHullShader) {
    Tweaks t = TweakApplier::GetTweaks();
    if (t.disableTessellation) {
        static std::atomic<int> skipped{0};
        if (skipped++ < 3) IPC_LOG("[D3D11] CreateHullShader → E_FAIL (disableTessellation)");
        if (ppHullShader) *ppHullShader = nullptr;
        return E_FAIL;
    }
    return g_origCreateHullShader(This, pShaderBytecode, BytecodeLength, pClassLinkage, ppHullShader);
}

HRESULT STDMETHODCALLTYPE HookCreateDomainShader(ID3D11Device* This,
    const void* pShaderBytecode, SIZE_T BytecodeLength,
    ID3D11ClassLinkage* pClassLinkage, ID3D11DomainShader** ppDomainShader) {
    Tweaks t = TweakApplier::GetTweaks();
    if (t.disableTessellation) {
        if (ppDomainShader) *ppDomainShader = nullptr;
        return E_FAIL;
    }
    return g_origCreateDomainShader(This, pShaderBytecode, BytecodeLength, pClassLinkage, ppDomainShader);
}

// ---- Sampler LOD bias / max mip ----
// Patches D3D11_SAMPLER_DESC before the game's sampler is created. Positive
// MipLODBias makes the GPU pick lower-detail mips sooner (less texture bandwidth);
// MaxLOD clamps the highest mip level used. Both reduce texture fetch cost.
HRESULT STDMETHODCALLTYPE HookCreateSamplerState(ID3D11Device* This,
    const D3D11_SAMPLER_DESC* pDesc, ID3D11SamplerState** ppSamplerState) {
    Tweaks t = TweakApplier::GetTweaks();
    if (pDesc && (t.lodBias != 0.0 || t.maxTextureMipLevel > 0)) {
        D3D11_SAMPLER_DESC patched = *pDesc;
        if (t.lodBias != 0.0) {
            patched.MipLODBias += (FLOAT)t.lodBias;
        }
        if (t.maxTextureMipLevel > 0) {
            // MaxLOD is a float; D3D11_FLT_MAX means "no limit". Clamp to the user value.
            patched.MaxLOD = (FLOAT)t.maxTextureMipLevel;
            if (patched.MinLOD > patched.MaxLOD) patched.MinLOD = patched.MaxLOD;
        }
        static std::atomic<int> logged{0};
        if (logged++ < 3) {
            char buf[160];
            std::snprintf(buf, sizeof(buf),
                "[D3D11] CreateSamplerState: MipLODBias %.2f→%.2f, MaxLOD %.1f→%.1f",
                pDesc->MipLODBias, patched.MipLODBias, pDesc->MaxLOD, patched.MaxLOD);
            IPC_LOG(buf);
        }
        return g_origCreateSamplerState(This, &patched, ppSamplerState);
    }
    return g_origCreateSamplerState(This, pDesc, ppSamplerState);
}

// ---- Geometry shader disable ----
// Returning E_FAIL from CreateGeometryShader makes the game skip its geometry
// path and fall back to the vertex-shader-only path (most engines handle this
// gracefully). Saves the per-vertex amplification cost.
HRESULT STDMETHODCALLTYPE HookCreateGeometryShader(ID3D11Device* This,
    const void* pShaderBytecode, SIZE_T BytecodeLength,
    ID3D11ClassLinkage* pClassLinkage, ID3D11GeometryShader** ppGeometryShader) {
    Tweaks t = TweakApplier::GetTweaks();
    if (t.disableGeometryShader) {
        static std::atomic<int> skipped{0};
        if (skipped++ < 3) IPC_LOG("[D3D11] CreateGeometryShader -> E_FAIL (disableGeometryShader)");
        if (ppGeometryShader) *ppGeometryShader = nullptr;
        return E_FAIL;
    }
    return g_origCreateGeometryShader(This, pShaderBytecode, BytecodeLength, pClassLinkage, ppGeometryShader);
}

HRESULT STDMETHODCALLTYPE HookCreateGeometryShaderWithStreamOutput(ID3D11Device* This,
    const void* pShaderBytecode, SIZE_T BytecodeLength, UINT NumEntries,
    const D3D11_SO_DECLARATION_ENTRY* pSODeclaration, UINT NumStrides,
    const UINT* pBufferStrides, UINT RasterizedStream,
    ID3D11ClassLinkage* pClassLinkage, ID3D11GeometryShader** ppGeometryShader) {
    Tweaks t = TweakApplier::GetTweaks();
    if (t.disableGeometryShader) {
        if (ppGeometryShader) *ppGeometryShader = nullptr;
        return E_FAIL;
    }
    return g_origCreateGSWithSO(This, pShaderBytecode, BytecodeLength, NumEntries,
        pSODeclaration, NumStrides, pBufferStrides, RasterizedStream,
        pClassLinkage, ppGeometryShader);
}

// ---- MSAA disable ----
// Forces SampleDesc.Count=1, Quality=0 on textures the game creates with MSAA.
// Affects render-target / depth-stencil textures (where MSAA lives); textures
// already at 1x are untouched. The swapchain then resolves at 1x — cheaper.
HRESULT STDMETHODCALLTYPE HookCreateTexture2D(ID3D11Device* This,
    const D3D11_TEXTURE2D_DESC* pDesc, const D3D11_SUBRESOURCE_DATA* pInitialData,
    ID3D11Texture2D** ppTexture2D) {
    Tweaks t = TweakApplier::GetTweaks();
    if (pDesc && t.msaaOff && pDesc->SampleDesc.Count > 1) {
        D3D11_TEXTURE2D_DESC patched = *pDesc;
        patched.SampleDesc.Count = 1;
        patched.SampleDesc.Quality = 0;
        static std::atomic<int> logged{0};
        if (logged++ < 3) {
            char buf[128];
            std::snprintf(buf, sizeof(buf),
                "[D3D11] CreateTexture2D: MSAA %ux%u -> 1x0", pDesc->SampleDesc.Count, pDesc->SampleDesc.Quality);
            IPC_LOG(buf);
        }
        return g_origCreateTexture2D(This, &patched, pInitialData, ppTexture2D);
    }
    return g_origCreateTexture2D(This, pDesc, pInitialData, ppTexture2D);
}

// ---- Small-draw cull (experimental) ----
// Drops draw calls whose IndexCount*InstanceCount (or VertexCount*) falls below
// the user threshold. Saves per-draw GPU setup on tiny draws. Off by default —
// can hide UI text/quads which often have low index counts. Pass-through when
// skipSmallDraws is off. Indirect draws can't be culled (count in GPU buffer).
static std::atomic<int> g_cullLogged{0};
static ID3D11DeviceContext_DrawIndexed_fn g_origDrawIndexed = nullptr;
static ID3D11DeviceContext_Draw_fn g_origDraw = nullptr;
static ID3D11DeviceContext_DrawIndexedInstanced_fn g_origDrawIndexedInstanced = nullptr;
static ID3D11DeviceContext_DrawInstanced_fn g_origDrawInstanced = nullptr;
static ID3D11DeviceContext_DrawAuto_fn g_origDrawAuto = nullptr;
static ID3D11DeviceContext_DrawIndexedInstancedIndirect_fn g_origDrawIndexedInstancedIndirect = nullptr;
static ID3D11DeviceContext_DrawInstancedIndirect_fn g_origDrawInstancedIndirect = nullptr;

static bool ShouldCullDraw(uint64_t count) {
    Tweaks t = TweakApplier::GetTweaks();
    if (!t.skipSmallDraws || t.skipSmallDrawThreshold <= 0) return false;
    if (count < (uint64_t)t.skipSmallDrawThreshold) {
        int n = g_cullLogged.fetch_add(1);
        if (n < 5) {
            char b[96];
            std::snprintf(b, sizeof(b), "[D3D11] draw culled (count=%llu)", (unsigned long long)count);
            IPC_LOG(b);
        }
        return true;
    }
    return false;
}

void STDMETHODCALLTYPE HookDrawIndexed(ID3D11DeviceContext* This, UINT IndexCount, UINT StartIndexLocation, INT BaseVertexLocation) {
    if (ShouldCullDraw(IndexCount)) return;
    return g_origDrawIndexed(This, IndexCount, StartIndexLocation, BaseVertexLocation);
}
void STDMETHODCALLTYPE HookDraw(ID3D11DeviceContext* This, UINT VertexCount, UINT StartVertexLocation) {
    if (ShouldCullDraw(VertexCount)) return;
    return g_origDraw(This, VertexCount, StartVertexLocation);
}
void STDMETHODCALLTYPE HookDrawAuto(ID3D11DeviceContext* This) {
    return g_origDrawAuto(This);
}
void STDMETHODCALLTYPE HookDrawIndexedInstanced(ID3D11DeviceContext* This, UINT IndexCountPerInstance, UINT InstanceCount, UINT StartIndexLocation, INT BaseVertexLocation, UINT StartInstanceLocation) {
    if (ShouldCullDraw((uint64_t)IndexCountPerInstance * InstanceCount)) return;
    return g_origDrawIndexedInstanced(This, IndexCountPerInstance, InstanceCount, StartIndexLocation, BaseVertexLocation, StartInstanceLocation);
}
void STDMETHODCALLTYPE HookDrawInstanced(ID3D11DeviceContext* This, UINT VertexCountPerInstance, UINT InstanceCount, UINT StartVertexLocation, UINT StartInstanceLocation) {
    if (ShouldCullDraw((uint64_t)VertexCountPerInstance * InstanceCount)) return;
    return g_origDrawInstanced(This, VertexCountPerInstance, InstanceCount, StartVertexLocation, StartInstanceLocation);
}
void STDMETHODCALLTYPE HookDrawIndexedInstancedIndirect(ID3D11DeviceContext* This, ID3D11Buffer* pBufferForArgs, UINT AlignedByteOffsetForArgs) {
    return g_origDrawIndexedInstancedIndirect(This, pBufferForArgs, AlignedByteOffsetForArgs);
}
void STDMETHODCALLTYPE HookDrawInstancedIndirect(ID3D11DeviceContext* This, ID3D11Buffer* pBufferForArgs, UINT AlignedByteOffsetForArgs) {
    return g_origDrawInstancedIndirect(This, pBufferForArgs, AlignedByteOffsetForArgs);
}

// ---- Vtable patching helpers ----

/// Patches a single vtable slot. Saves the original to *originalOut, then writes
/// the new function pointer. Uses VirtualProtect to make the vtable writable.
/// COM vtables are in read-only memory by default.
static bool PatchVtable(void** vtable, int index, void* newFn, void** originalOut) {
    void* target = vtable + index;
    DWORD oldProtect = 0;
    if (!VirtualProtect(target, sizeof(void*), PAGE_READWRITE, &oldProtect)) {
        HOOK_LOG("PatchVtable: VirtualProtect failed.");
        return false;
    }
    *originalOut = vtable[index];   // save original
    vtable[index] = newFn;          // install hook
    DWORD dummy;
    VirtualProtect(target, sizeof(void*), oldProtect, &dummy);
    return true;
}

/// Creates a dummy D3D11 device + swapchain to obtain vtable pointers.
/// The vtable is shared across all instances of the same COM interface, so
/// patching the dummy's vtable affects every device the game creates later.
static bool CreateDummyDeviceAndSwapChain(
    ID3D11Device** ppDevice, IDXGISwapChain** ppSwapChain) {
    // Minimal window for the dummy swapchain (invisible).
    WNDCLASSEXA wc = {};
    wc.lpfnWndProc = DefWindowProcA;
    wc.hInstance = GetModuleHandleA(nullptr);
    wc.lpszClassName = "GameLagReducerDummy";
    RegisterClassExA(&wc);
    HWND hwnd = CreateWindowExA(0, "GameLagReducerDummy", "", WS_OVERLAPPED,
        0, 0, 1, 1, nullptr, nullptr, wc.hInstance, nullptr);
    if (!hwnd) {
        HOOK_LOG("CreateDummyDevice: CreateWindow failed.");
        return false;
    }

    DXGI_SWAP_CHAIN_DESC scd = {};
    scd.BufferCount = 1;
    scd.BufferDesc.Width = 1;
    scd.BufferDesc.Height = 1;
    scd.BufferDesc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    scd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    scd.OutputWindow = hwnd;
    scd.SampleDesc.Count = 1;
    scd.Windowed = TRUE;

    D3D_FEATURE_LEVEL fl;
    HRESULT hr = D3D11CreateDeviceAndSwapChain(
        nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, 0,
        nullptr, 0, D3D11_SDK_VERSION,
        &scd, ppSwapChain, ppDevice, &fl, nullptr);

    DestroyWindow(hwnd);
    UnregisterClassA("GameLagReducerDummy", wc.hInstance);

    if (FAILED(hr)) {
        HOOK_LOG("CreateDummyDevice: D3D11CreateDeviceAndSwapChain failed.");
        return false;
    }
    return true;
}

// ---- Public API ----

bool D3D11Hook::Install() {
    std::lock_guard<std::mutex> lock(g_hookMtx);
    if (g_installed) return true;

    HOOK_LOG("D3D11Hook: installing...");
    IPC_LOG("[D3D11] Installing hooks...");

    // Create dummy device + swapchain to get vtables.
    ID3D11Device* device = nullptr;
    IDXGISwapChain* swapChain = nullptr;
    if (!CreateDummyDeviceAndSwapChain(&device, &swapChain)) {
        IPC_LOG("[D3D11] Failed to create dummy device — D3D11 not available?");
        return false;
    }

    // Helper to release the dummy objects. The vtable stays patched (process-global).
    auto releaseDummy = [&] {
        if (swapChain) swapChain->Release();
        if (device) device->Release();
    };

    // IDXGISwapChain vtable: Present is index 8, ResizeBuffers is index 13.
    // (Standard DXGI vtable order: QueryInterface, AddRef, Release, SetPrivateData,
    //  SetPrivateDataInterface, GetPrivateData, GetParent, GetDevice,
    //  Present, GetBuffer, SetFullscreenState, GetFullscreenState, GetDesc,
    //  ResizeBuffers, ResizeTarget, ...)
    void** swapVtable = *reinterpret_cast<void***>(swapChain);
    if (!PatchVtable(swapVtable, 8, (void*)HookPresent, (void**)&g_origPresent)) {
        IPC_LOG("[D3D11] Failed to hook Present.");
        releaseDummy();
        return false;
    }
    if (!PatchVtable(swapVtable, 13, (void*)HookResizeBuffers, (void**)&g_origResizeBuffers)) {
        IPC_LOG("[D3D11] Failed to hook ResizeBuffers.");
        releaseDummy();
        return false;
    }

    // ID3D11Device vtable (inherits IUnknown: QueryInterface=0, AddRef=1, Release=2):
    //   CreateBuffer(3), CreateTexture1D(4), CreateTexture2D(5), CreateTexture3D(6),
    //   CreateShaderResourceView(7), CreateUnorderedAccessView(8),
    //   CreateRenderTargetView(9), CreateDepthStencilView(10), CreateInputLayout(11),
    //   CreateVertexShader(12), CreateGeometryShader(13),
    //   CreateGeometryShaderWithStreamOutput(14), CreatePixelShader(15),
    //   CreateHullShader(16), CreateDomainShader(17), CreateComputeShader(18).
    // (Verified against d3d11.h — ID3D11Device : public IUnknown.)
    void** devVtable = *reinterpret_cast<void***>(device);
    if (!PatchVtable(devVtable, 12, (void*)HookCreateVertexShader, (void**)&g_origCreateVertexShader) ||
        !PatchVtable(devVtable, 15, (void*)HookCreatePixelShader, (void**)&g_origCreatePixelShader) ||
        !PatchVtable(devVtable, 18, (void*)HookCreateComputeShader, (void**)&g_origCreateComputeShader) ||
        !PatchVtable(devVtable, 16, (void*)HookCreateHullShader, (void**)&g_origCreateHullShader) ||
        !PatchVtable(devVtable, 17, (void*)HookCreateDomainShader, (void**)&g_origCreateDomainShader) ||
        !PatchVtable(devVtable, 23, (void*)HookCreateSamplerState, (void**)&g_origCreateSamplerState) ||
        !PatchVtable(devVtable, 13, (void*)HookCreateGeometryShader, (void**)&g_origCreateGeometryShader) ||
        !PatchVtable(devVtable, 14, (void*)HookCreateGeometryShaderWithStreamOutput, (void**)&g_origCreateGSWithSO) ||
        !PatchVtable(devVtable, 5, (void*)HookCreateTexture2D, (void**)&g_origCreateTexture2D)) {
        IPC_LOG("[D3D11] Failed to hook Create*Shader/Sampler/Texture.");
        releaseDummy();
        return false;
    }

    // Small-draw cull: hook the immediate context's draw calls. Best-effort —
    // partial failure only disables the cull, not the whole install. Indices
    // verified against d3d11.h: DeviceContext DrawIndexed=12, Draw=13,
    // DrawIndexedInstanced=20, DrawInstanced=21, DrawAuto=38,
    // DrawIndexedInstancedIndirect=39, DrawInstancedIndirect=40.
    ID3D11DeviceContext* ctx = nullptr;
    device->GetImmediateContext(&ctx);
    if (ctx) {
        void** ctxVtable = *reinterpret_cast<void***>(ctx);
        bool ctxOk =
            PatchVtable(ctxVtable, 12, (void*)HookDrawIndexed, (void**)&g_origDrawIndexed) &&
            PatchVtable(ctxVtable, 13, (void*)HookDraw, (void**)&g_origDraw) &&
            PatchVtable(ctxVtable, 20, (void*)HookDrawIndexedInstanced, (void**)&g_origDrawIndexedInstanced) &&
            PatchVtable(ctxVtable, 21, (void*)HookDrawInstanced, (void**)&g_origDrawInstanced) &&
            PatchVtable(ctxVtable, 38, (void*)HookDrawAuto, (void**)&g_origDrawAuto) &&
            PatchVtable(ctxVtable, 39, (void*)HookDrawIndexedInstancedIndirect, (void**)&g_origDrawIndexedInstancedIndirect) &&
            PatchVtable(ctxVtable, 40, (void*)HookDrawInstancedIndirect, (void**)&g_origDrawInstancedIndirect);
        if (ctxOk) {
            IPC_LOG("[D3D11] context draw-hooks installed (small-draw cull available).");
        } else {
            IPC_LOG("[D3D11] context draw-hook partial/failed — small-draw cull inactive.");
        }
        ctx->Release();
    } else {
        IPC_LOG("[D3D11] no immediate context — small-draw cull unavailable.");
    }

    g_installed = true;
    IPC_LOG("[D3D11] Hooks installed (Present, ResizeBuffers, Create*Shader, Sampler, Texture2D, GS, Draw cull).");
    HOOK_LOG("D3D11Hook: installed.");
    releaseDummy();
    return g_installed;
}

void D3D11Hook::Uninstall() {
    std::lock_guard<std::mutex> lock(g_hookMtx);
    if (!g_installed) return;

    // Restore original vtable entries. We need a live instance to get the vtable,
    // but since the game may have closed, we just leave the hooks in place —
    // process is exiting anyway. This is a no-op for safety.
    g_installed = false;
    HOOK_LOG("D3D11Hook: uninstalled (process exiting, vtables not restored).");
}

bool D3D11Hook::IsInstalled() {
    return g_installed;
}

}  // namespace hookdll
