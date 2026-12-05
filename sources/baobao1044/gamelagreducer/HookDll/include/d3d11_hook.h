#pragma once

#include <windows.h>
#include <dxgi.h>
#include <d3d11.h>
#include "ipc_client.h"

namespace hookdll {

// Function pointer typedefs for the original (unhooked) vtable entries.
// Used to save/restore originals and forward calls from trampolines.
using IDXGISwapChain_Present_fn = HRESULT(STDMETHODCALLTYPE*)(IDXGISwapChain*, UINT, UINT);
using IDXGISwapChain_ResizeBuffers_fn = HRESULT(STDMETHODCALLTYPE*)(IDXGISwapChain*,
    UINT, UINT, UINT, DXGI_FORMAT, UINT);
using ID3D11Device_CreateVertexShader_fn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*,
    const void*, SIZE_T, ID3D11ClassLinkage*, ID3D11VertexShader**);
using ID3D11Device_CreatePixelShader_fn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*,
    const void*, SIZE_T, ID3D11ClassLinkage*, ID3D11PixelShader**);
using ID3D11Device_CreateComputeShader_fn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*,
    const void*, SIZE_T, ID3D11ClassLinkage*, ID3D11ComputeShader**);
using ID3D11Device_CreateHullShader_fn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*,
    const void*, SIZE_T, ID3D11ClassLinkage*, ID3D11HullShader**);
using ID3D11Device_CreateDomainShader_fn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*,
    const void*, SIZE_T, ID3D11ClassLinkage*, ID3D11DomainShader**);
using ID3D11Device_CreateSamplerState_fn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*,
    const D3D11_SAMPLER_DESC*, ID3D11SamplerState**);
using ID3D11Device_CreateGeometryShader_fn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*,
    const void*, SIZE_T, ID3D11ClassLinkage*, ID3D11GeometryShader**);
using ID3D11Device_CreateGeometryShaderWithStreamOutput_fn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*,
    const void*, SIZE_T, UINT, const D3D11_SO_DECLARATION_ENTRY*, UINT, const UINT*,
    UINT, ID3D11ClassLinkage*, ID3D11GeometryShader**);
using ID3D11Device_CreateTexture2D_fn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*,
    const D3D11_TEXTURE2D_DESC*, const D3D11_SUBRESOURCE_DATA*, ID3D11Texture2D**);

// ID3D11DeviceContext draw-call typedefs (for experimental small-draw cull).
// Vtable indices verified against d3d11.h (10.0.26100.0): the DeviceContext
// virtual order is NOT contiguous — indices are 12,13,20,21,38,39,40.
using ID3D11DeviceContext_DrawIndexed_fn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT, INT);
using ID3D11DeviceContext_Draw_fn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT);
using ID3D11DeviceContext_DrawIndexedInstanced_fn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT, UINT, INT, UINT);
using ID3D11DeviceContext_DrawInstanced_fn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT, UINT, UINT);
using ID3D11DeviceContext_DrawAuto_fn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*);
using ID3D11DeviceContext_DrawIndexedInstancedIndirect_fn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, ID3D11Buffer*, UINT);
using ID3D11DeviceContext_DrawInstancedIndirect_fn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, ID3D11Buffer*, UINT);

/// D3D11/DXGI hook via vtable patching. No external dependency (no MinHook).
///
/// Technique: create a dummy device+swapchain, read the vtable pointers, and
/// overwrite the vtable entries we care about with our own trampolines. Because
/// D3D11 COM interfaces share a single vtable per interface type across all
/// instances, patching the dummy's vtable affects every device the game creates
/// afterwards.
///
/// Phase 3 hooks:
///   - IDXGISwapChain::Present        → log frame, apply FPS cap (Phase 5)
///   - IDXGISwapChain::ResizeBuffers   → apply render scale (Phase 5)
///   - ID3D11Device::CreateVertexShader / CreatePixelShader / CreateComputeShader
///     → capture shader bytecode (Phase 4 will modify + replace)
///
/// All hooks log via IPC and forward to the original (no behavior change yet).
class D3D11Hook {
public:
    /// Installs all D3D11/DXGI hooks. Returns true on success.
    /// Must be called after the IPC client has connected (so logs reach the Launcher).
    static bool Install();

    /// Removes all hooks. Called on DLL detach.
    static void Uninstall();

    /// True if hooks are currently installed.
    static bool IsInstalled();
};

}  // namespace hookdll
