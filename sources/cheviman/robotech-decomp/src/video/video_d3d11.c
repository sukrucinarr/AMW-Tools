/**
 *    Name:        video_d3d11.c
 *    Description: the video interface's first backend: Direct3D 11, through xboxrecomp's D3D8 layer
 *    Version:     0.2.0
 *    Created:     29-11-2026
 *    Modified:    30-11-2026
 *    Author:      Sebastian Toyos
 *
 *    video.h says what the bridge draws through; this is that on Windows. The fixed pipeline goes to
 *    xboxrecomp's D3D8 layer (src/d3d: a Direct3D 8 device over Direct3D 11, which takes the console's
 *    texture formats and its swizzled and block-compressed texels as they are); what the layer has no
 *    call for is done on its Direct3D 11 device directly: the clear of a part of the target, the cube a
 *    target is sampled through, the frame read back, the vertex programs run as shader model 5 vertex
 *    shaders (vertex_program_hlsl.c writes them). The window and its keys are here too.
 *
 *    The calls are the ones d3d11_bridge.c made before the interface existed, in the same order. What
 *    the layer does otherwise than the console is put right here: the clears of a part of the target, and
 *    the draws with their vertices on the screen already in a viewport that is a part of it.
 */
#define COBJMACROS
#include <windows.h>
#include <d3d11.h>
#include <mmsystem.h>     /* timeBeginPeriod, which WIN32_LEAN_AND_MEAN leaves out */
#include <d3dcompiler.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <xbox/xboxrecomp.h>

#include "video.h"

/* xboxrecomp's D3D8 layer, internal accessors (src/d3d/d3d8_internal.h). */
extern ID3D11Device *d3d8_GetD3D11Device(void);
extern ID3D11DeviceContext *d3d8_GetD3D11Context(void);
extern IDXGISwapChain *d3d8_GetSwapChain(void);
extern UINT d3d8_GetBackbufferWidth(void);
extern UINT d3d8_GetBackbufferHeight(void);
extern BOOL d3d8_format_is_compressed(D3DFORMAT fmt);
/* and what its draws do before drawing: shaders, combiners, states (d3d8_device.c) */
extern void d3d8_shaders_prepare_draw(DWORD handle);
extern BOOL d3d8_combiners_prepare_draw(void);
extern void d3d8_states_apply(void);

/* The interface's values are the layer's: checked here, so that passing them through is right. */
#define SAME(a, b) C_ASSERT((int)(a) == (int)(b))
SAME(VIDEO_CLEAR_COLOR, D3DCLEAR_TARGET);       SAME(VIDEO_CLEAR_DEPTH, D3DCLEAR_ZBUFFER);
SAME(VIDEO_CLEAR_STENCIL, D3DCLEAR_STENCIL);
SAME(VIDEO_VIEW, D3DTS_VIEW);                   SAME(VIDEO_PROJECTION, D3DTS_PROJECTION);
SAME(VIDEO_TEXTURE0, D3DTS_TEXTURE0);           SAME(VIDEO_WORLD, D3DTS_WORLD);
SAME(VIDEO_RS_ZENABLE, D3DRS_ZENABLE);          SAME(VIDEO_RS_FILLMODE, D3DRS_FILLMODE);
SAME(VIDEO_RS_SHADEMODE, D3DRS_SHADEMODE);      SAME(VIDEO_RS_ZWRITEENABLE, D3DRS_ZWRITEENABLE);
SAME(VIDEO_RS_ALPHATESTENABLE, D3DRS_ALPHATESTENABLE);
SAME(VIDEO_RS_SRCBLEND, D3DRS_SRCBLEND);        SAME(VIDEO_RS_DESTBLEND, D3DRS_DESTBLEND);
SAME(VIDEO_RS_CULLMODE, D3DRS_CULLMODE);        SAME(VIDEO_RS_ZFUNC, D3DRS_ZFUNC);
SAME(VIDEO_RS_ALPHAREF, D3DRS_ALPHAREF);        SAME(VIDEO_RS_ALPHAFUNC, D3DRS_ALPHAFUNC);
SAME(VIDEO_RS_DITHERENABLE, D3DRS_DITHERENABLE);
SAME(VIDEO_RS_ALPHABLENDENABLE, D3DRS_ALPHABLENDENABLE);
SAME(VIDEO_RS_FOGENABLE, D3DRS_FOGENABLE);      SAME(VIDEO_RS_SPECULARENABLE, D3DRS_SPECULARENABLE);
SAME(VIDEO_RS_FOGCOLOR, D3DRS_FOGCOLOR);        SAME(VIDEO_RS_FOGTABLEMODE, D3DRS_FOGTABLEMODE);
SAME(VIDEO_RS_FOGSTART, D3DRS_FOGSTART);        SAME(VIDEO_RS_FOGEND, D3DRS_FOGEND);
SAME(VIDEO_RS_FOGDENSITY, D3DRS_FOGDENSITY);    SAME(VIDEO_RS_EDGEANTIALIAS, D3DRS_EDGEANTIALIAS);
SAME(VIDEO_RS_RANGEFOGENABLE, D3DRS_RANGEFOGENABLE);
SAME(VIDEO_RS_STENCILENABLE, D3DRS_STENCILENABLE);
SAME(VIDEO_RS_STENCILFAIL, D3DRS_STENCILFAIL);  SAME(VIDEO_RS_STENCILZFAIL, D3DRS_STENCILZFAIL);
SAME(VIDEO_RS_STENCILPASS, D3DRS_STENCILPASS);  SAME(VIDEO_RS_STENCILFUNC, D3DRS_STENCILFUNC);
SAME(VIDEO_RS_STENCILREF, D3DRS_STENCILREF);    SAME(VIDEO_RS_STENCILMASK, D3DRS_STENCILMASK);
SAME(VIDEO_RS_STENCILWRITEMASK, D3DRS_STENCILWRITEMASK);
SAME(VIDEO_RS_TEXTUREFACTOR, D3DRS_TEXTUREFACTOR);
SAME(VIDEO_RS_WRAP0, D3DRS_WRAP0);              SAME(VIDEO_RS_WRAP1, D3DRS_WRAP1);
SAME(VIDEO_RS_WRAP2, D3DRS_WRAP2);              SAME(VIDEO_RS_WRAP3, D3DRS_WRAP3);
SAME(VIDEO_RS_LIGHTING, D3DRS_LIGHTING);        SAME(VIDEO_RS_AMBIENT, D3DRS_AMBIENT);
SAME(VIDEO_RS_COLORVERTEX, D3DRS_COLORVERTEX);  SAME(VIDEO_RS_LOCALVIEWER, D3DRS_LOCALVIEWER);
SAME(VIDEO_RS_NORMALIZENORMALS, D3DRS_NORMALIZENORMALS);
SAME(VIDEO_RS_DIFFUSEMATERIALSOURCE, D3DRS_DIFFUSEMATERIALSOURCE);
SAME(VIDEO_RS_SPECULARMATERIALSOURCE, D3DRS_SPECULARMATERIALSOURCE);
SAME(VIDEO_RS_AMBIENTMATERIALSOURCE, D3DRS_AMBIENTMATERIALSOURCE);
SAME(VIDEO_RS_EMISSIVEMATERIALSOURCE, D3DRS_EMISSIVEMATERIALSOURCE);
SAME(VIDEO_RS_POINTSIZE, D3DRS_POINTSIZE);      SAME(VIDEO_RS_POINTSIZE_MIN, D3DRS_POINTSIZE_MIN);
SAME(VIDEO_RS_POINTSPRITEENABLE, D3DRS_POINTSPRITEENABLE);
SAME(VIDEO_RS_POINTSCALEENABLE, D3DRS_POINTSCALEENABLE);
SAME(VIDEO_RS_COLORWRITEENABLE, D3DRS_COLORWRITEENABLE);
SAME(VIDEO_RS_BLENDOP, D3DRS_BLENDOP);
SAME(VIDEO_CMP_NEVER, D3DCMP_NEVER);            SAME(VIDEO_CMP_ALWAYS, D3DCMP_ALWAYS);
SAME(VIDEO_BLEND_ZERO, D3DBLEND_ZERO);          SAME(VIDEO_BLEND_ONE, D3DBLEND_ONE);
SAME(VIDEO_BLEND_SRCCOLOR, D3DBLEND_SRCCOLOR);  SAME(VIDEO_BLEND_INVSRCCOLOR, D3DBLEND_INVSRCCOLOR);
SAME(VIDEO_BLEND_SRCALPHA, D3DBLEND_SRCALPHA);  SAME(VIDEO_BLEND_INVSRCALPHA, D3DBLEND_INVSRCALPHA);
SAME(VIDEO_BLEND_DESTALPHA, D3DBLEND_DESTALPHA); SAME(VIDEO_BLEND_INVDESTALPHA, D3DBLEND_INVDESTALPHA);
SAME(VIDEO_BLEND_DESTCOLOR, D3DBLEND_DESTCOLOR); SAME(VIDEO_BLEND_INVDESTCOLOR, D3DBLEND_INVDESTCOLOR);
SAME(VIDEO_BLEND_SRCALPHASAT, D3DBLEND_SRCALPHASAT);
SAME(VIDEO_CULL_NONE, D3DCULL_NONE);            SAME(VIDEO_CULL_CW, D3DCULL_CW);
SAME(VIDEO_CULL_CCW, D3DCULL_CCW);
SAME(VIDEO_FILL_POINT, D3DFILL_POINT);          SAME(VIDEO_FILL_WIREFRAME, D3DFILL_WIREFRAME);
SAME(VIDEO_FILL_SOLID, D3DFILL_SOLID);
SAME(VIDEO_TSS_COLOROP, D3DTSS_COLOROP);        SAME(VIDEO_TSS_COLORARG1, D3DTSS_COLORARG1);
SAME(VIDEO_TSS_COLORARG2, D3DTSS_COLORARG2);    SAME(VIDEO_TSS_ALPHAOP, D3DTSS_ALPHAOP);
SAME(VIDEO_TSS_ALPHAARG1, D3DTSS_ALPHAARG1);    SAME(VIDEO_TSS_ALPHAARG2, D3DTSS_ALPHAARG2);
SAME(VIDEO_TSS_TEXCOORDINDEX, D3DTSS_TEXCOORDINDEX);
SAME(VIDEO_TSS_ADDRESSU, D3DTSS_ADDRESSU);      SAME(VIDEO_TSS_ADDRESSV, D3DTSS_ADDRESSV);
SAME(VIDEO_TSS_MAGFILTER, D3DTSS_MAGFILTER);    SAME(VIDEO_TSS_MINFILTER, D3DTSS_MINFILTER);
SAME(VIDEO_TSS_MIPFILTER, D3DTSS_MIPFILTER);    SAME(VIDEO_TSS_MIPMAPLODBIAS, D3DTSS_MIPMAPLODBIAS);
SAME(VIDEO_TSS_MAXMIPLEVEL, D3DTSS_MAXMIPLEVEL); SAME(VIDEO_TSS_MAXANISOTROPY, D3DTSS_MAXANISOTROPY);
SAME(VIDEO_TSS_RESULTARG, D3DTSS_RESULTARG);
SAME(VIDEO_TOP_DISABLE, D3DTOP_DISABLE);        SAME(VIDEO_TOP_SELECTARG1, D3DTOP_SELECTARG1);
SAME(VIDEO_TOP_MODULATE, D3DTOP_MODULATE);      SAME(VIDEO_TOP_BLENDDIFFUSEALPHA, D3DTOP_BLENDDIFFUSEALPHA);
SAME(VIDEO_TOP_BLENDTEXTUREALPHA, D3DTOP_BLENDTEXTUREALPHA);
SAME(VIDEO_TOP_BLENDFACTORALPHA, D3DTOP_BLENDFACTORALPHA);
SAME(VIDEO_TOP_BLENDCURRENTALPHA, D3DTOP_BLENDCURRENTALPHA);
SAME(VIDEO_TOP_PREMODULATE, D3DTOP_PREMODULATE); SAME(VIDEO_TOP_DOTPRODUCT3, D3DTOP_DOTPRODUCT3);
SAME(VIDEO_TOP_MULTIPLYADD, D3DTOP_MULTIPLYADD); SAME(VIDEO_TOP_LERP, D3DTOP_LERP);
SAME(VIDEO_ADDRESS_CLAMP, D3DTADDRESS_CLAMP);   SAME(VIDEO_FILTER_LINEAR, D3DTEXF_LINEAR);
SAME(VIDEO_FILTER_ANISOTROPIC, D3DTEXF_ANISOTROPIC);
SAME(VIDEO_FVF_POSITION_MASK, D3DFVF_POSITION_MASK); SAME(VIDEO_FVF_XYZRHW, D3DFVF_XYZRHW);
SAME(VIDEO_FVF_NORMAL, D3DFVF_NORMAL);          SAME(VIDEO_FVF_DIFFUSE, D3DFVF_DIFFUSE);
SAME(VIDEO_FVF_SPECULAR, D3DFVF_SPECULAR);      SAME(VIDEO_FVF_TEX4, D3DFVF_TEX4);
SAME(VIDEO_POINTS, D3DPT_POINTLIST);            SAME(VIDEO_LINES, D3DPT_LINELIST);
SAME(VIDEO_LINE_STRIP, D3DPT_LINESTRIP);        SAME(VIDEO_TRIANGLES, D3DPT_TRIANGLELIST);
SAME(VIDEO_TRIANGLE_STRIP, D3DPT_TRIANGLESTRIP); SAME(VIDEO_TRIANGLE_FAN, D3DPT_TRIANGLEFAN);
SAME(VIDEO_QUADS, D3DPT_QUADLIST);
/* and its structures, which the layer reads as Direct3D 8's */
C_ASSERT(sizeof(VideoViewport) == sizeof(D3DVIEWPORT8));
C_ASSERT(sizeof(VideoMaterial) == sizeof(D3DMATERIAL8));
C_ASSERT(sizeof(VideoLight) == sizeof(D3DLIGHT8));

static IDirect3DDevice8 *s_dev;
static HWND s_hwnd;
static VideoViewport s_view;        /* video_SetViewport's */
static uint32_t s_format;           /* video_SetVertexFormat's */

/* ── The window ────────────────────────────────────────────── */

/* xboxrecomp's key table (src/input/keyboard.c). With RECOMP_KEYBOARD=1 the
 * emulated pad reads it: arrows the d-pad, Enter START, Z X C V for A B X Y,
 * W A S D the left stick (the table's comments have the rest). */
extern void xbox_InputKeySet(int vk, int down);
extern void xbox_InputKeysClear(void);
extern int xbox_InputWin32SideVk(int vk, uint32_t lparam);

static void window_key(WPARAM w, LPARAM l, int down)
{
    int side = xbox_InputWin32SideVk((int)w, (uint32_t)l);

    xbox_InputKeySet((int)w, down);
    if (side)
        xbox_InputKeySet(side, down);
    /* With both Shifts held Windows sends one key-up, for the last. */
    if (!down && w == VK_SHIFT) {
        xbox_InputKeySet(VK_LSHIFT, 0);
        xbox_InputKeySet(VK_RSHIFT, 0);
    }
}

static LRESULT CALLBACK window_proc(HWND h, UINT m, WPARAM w, LPARAM l)
{
    switch (m) {
    case WM_CLOSE:
    case WM_DESTROY:
        /* The layer's message pump (Swap) ends the process on WM_QUIT. */
        PostQuitMessage(0);
        return 0;
    case WM_KEYDOWN:
    case WM_SYSKEYDOWN:
        window_key(w, l, 1);
        return m == WM_SYSKEYDOWN ? DefWindowProcA(h, m, w, l) : 0;
    case WM_KEYUP:
    case WM_SYSKEYUP:
        window_key(w, l, 0);
        return m == WM_SYSKEYUP ? DefWindowProcA(h, m, w, l) : 0;
    case WM_KILLFOCUS:
        xbox_InputKeysClear();
        return 0;
    }
    return DefWindowProcA(h, m, w, l);
}

/* The window D3D11 presents into. Made on the game's thread, the one that
 * presents, because presenting is where its messages are pumped. The picture
 * is scaled to the window (ROBOTECH_WINDOW_SCALE, 2 by default). */
static HWND window_make(UINT width, UINT height)
{
    WNDCLASSA wc;
    RECT r;
    const char *s = getenv("ROBOTECH_WINDOW_SCALE");
    int scale = s ? atoi(s) : 2;
    DWORD style = WS_OVERLAPPEDWINDOW;

    if (scale < 1)
        scale = 1;
    memset(&wc, 0, sizeof wc);
    wc.lpfnWndProc = window_proc;
    wc.hInstance = GetModuleHandleA(NULL);
    wc.hCursor = LoadCursor(NULL, IDC_ARROW);
    wc.lpszClassName = "RobotechD3D11";
    RegisterClassA(&wc);

    r.left = r.top = 0;
    r.right = (LONG)(width * (UINT)scale);
    r.bottom = (LONG)(height * (UINT)scale);
    AdjustWindowRect(&r, style, FALSE);
    return CreateWindowA(wc.lpszClassName, "Robotech: Battlecry", style | WS_VISIBLE,
                         CW_USEDEFAULT, CW_USEDEFAULT, r.right - r.left, r.bottom - r.top,
                         NULL, NULL, wc.hInstance, NULL);
}

/* ── The screen ────────────────────────────────────────────── */

/* The formats and the multisample type keep the console's values, which the
 * layer takes as they are. The host device is windowed whatever the game asks
 * for. */
int video_Open(const VideoMode *mode)
{
    D3DPRESENT_PARAMETERS pp;
    IDirect3D8 *d3d;
    HRESULT hr;

    if (s_dev)
        return 1;
    memset(&pp, 0, sizeof pp);
    pp.BackBufferWidth = mode->width;
    pp.BackBufferHeight = mode->height;
    pp.BackBufferFormat = (D3DFORMAT)mode->color_format;
    pp.BackBufferCount = mode->back_buffers;
    pp.MultiSampleType = (D3DMULTISAMPLE_TYPE)mode->multisample;
    pp.SwapEffect = (D3DSWAPEFFECT)mode->swap_effect;
    pp.EnableAutoDepthStencil = mode->depth;
    pp.AutoDepthStencilFormat = (D3DFORMAT)mode->depth_format;
    pp.Flags = mode->flags;
    pp.FullScreen_RefreshRateInHz = mode->refresh_hz;
    pp.FullScreen_PresentationInterval = mode->interval;
    pp.Windowed = TRUE;

    s_hwnd = window_make(pp.BackBufferWidth, pp.BackBufferHeight);
    pp.hDeviceWindow = s_hwnd;
    d3d = xbox_Direct3DCreate8(0);
    hr = d3d->lpVtbl->CreateDevice(d3d, 0, 0, s_hwnd, 0, &pp, &s_dev);
    fprintf(stderr, "[D3D11] device %ux%u format 0x%X multisample 0x%X depth 0x%X: %s (0x%08lX)\n",
            pp.BackBufferWidth, pp.BackBufferHeight, (unsigned)pp.BackBufferFormat,
            (unsigned)pp.MultiSampleType, (unsigned)pp.AutoDepthStencilFormat,
            SUCCEEDED(hr) ? "created" : "failed", (unsigned long)hr);
    if (FAILED(hr))
        s_dev = NULL;
    s_view.width = pp.BackBufferWidth;      /* the layer's first */
    s_view.height = pp.BackBufferHeight;
    s_view.max_z = 1.0f;
    return s_dev != NULL;
}

int video_Ready(void)
{
    return s_dev != NULL;
}

unsigned video_Width(void)
{
    return d3d8_GetBackbufferWidth();
}

unsigned video_Height(void)
{
    return d3d8_GetBackbufferHeight();
}

/* The layer's Clear takes all of the target and leaves its rectangles out (dev_Clear), since Direct3D 11
 * clears a whole view; and none of its calls clears a part of a depth buffer. So a part is drawn: a
 * triangle over all of a viewport that is the part, its nearest and its farthest depth the one to leave,
 * written with no test. */
static struct {
    ID3D11DeviceContext *recorder;
    ID3D11VertexShader *vertex;
    ID3D11PixelShader *pixel;
    ID3D11Buffer *color;
    ID3D11RasterizerState *raster;
    ID3D11DepthStencilState *depth[4];      /* 1 writes the depth, 2 the stencil, 3 the two, 0 neither */
} s_part;

/* What a part is drawn with, made at the first. Returns 0 when it cannot be. */
static int part_make(void)
{
    static const char hlsl[] =
        "cbuffer Part : register(b0) { float4 color; };\n"
        "float4 vertex(uint id : SV_VertexID) : SV_Position\n"
        "{ return float4(id == 2 ? 3 : -1, id == 1 ? 3 : -1, 0, 1); }\n"
        "float4 pixel() : SV_Target { return color; }\n";
    static int tried;
    ID3D11Device *dev = d3d8_GetD3D11Device();
    ID3DBlob *vs = NULL, *ps = NULL;
    D3D11_BUFFER_DESC bd;
    D3D11_RASTERIZER_DESC rd;
    D3D11_DEPTH_STENCIL_DESC dd;
    HRESULT hr;
    int i;

    if (tried)
        return s_part.recorder != NULL;
    tried = 1;
    hr = D3DCompile(hlsl, sizeof hlsl - 1, "clear", NULL, NULL, "vertex", "vs_4_0", 0, 0, &vs, NULL);
    if (SUCCEEDED(hr))
        hr = D3DCompile(hlsl, sizeof hlsl - 1, "clear", NULL, NULL, "pixel", "ps_4_0", 0, 0, &ps, NULL);
    if (SUCCEEDED(hr))
        hr = ID3D11Device_CreateVertexShader(dev, ID3D10Blob_GetBufferPointer(vs), ID3D10Blob_GetBufferSize(vs),
                                             NULL, &s_part.vertex);
    if (SUCCEEDED(hr))
        hr = ID3D11Device_CreatePixelShader(dev, ID3D10Blob_GetBufferPointer(ps), ID3D10Blob_GetBufferSize(ps),
                                            NULL, &s_part.pixel);
    if (SUCCEEDED(hr)) {
        memset(&bd, 0, sizeof bd);
        bd.ByteWidth = 4 * sizeof(float);
        bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
        hr = ID3D11Device_CreateBuffer(dev, &bd, NULL, &s_part.color);
    }
    if (SUCCEEDED(hr)) {
        memset(&rd, 0, sizeof rd);
        rd.FillMode = D3D11_FILL_SOLID;
        rd.CullMode = D3D11_CULL_NONE;
        rd.DepthClipEnable = TRUE;
        hr = ID3D11Device_CreateRasterizerState(dev, &rd, &s_part.raster);
    }
    for (i = 0; i < 4 && SUCCEEDED(hr); i++) {
        memset(&dd, 0, sizeof dd);
        dd.DepthEnable = (i & 1) != 0;
        dd.DepthWriteMask = D3D11_DEPTH_WRITE_MASK_ALL;
        dd.DepthFunc = D3D11_COMPARISON_ALWAYS;
        dd.StencilEnable = (i & 2) != 0;
        dd.StencilReadMask = dd.StencilWriteMask = 0xFF;
        dd.FrontFace.StencilFunc = D3D11_COMPARISON_ALWAYS;
        dd.FrontFace.StencilFailOp = D3D11_STENCIL_OP_REPLACE;
        dd.FrontFace.StencilDepthFailOp = D3D11_STENCIL_OP_REPLACE;
        dd.FrontFace.StencilPassOp = D3D11_STENCIL_OP_REPLACE;
        dd.BackFace = dd.FrontFace;
        hr = ID3D11Device_CreateDepthStencilState(dev, &dd, &s_part.depth[i]);
    }
    if (SUCCEEDED(hr))
        hr = ID3D11Device_CreateDeferredContext(dev, 0, &s_part.recorder);
    if (vs)
        ID3D10Blob_Release(vs);
    if (ps)
        ID3D10Blob_Release(ps);
    if (FAILED(hr)) {
        s_part.recorder = NULL;
        fprintf(stderr, "[D3D11] clears of a part of the target: not set up (0x%08lX), they take all of it\n",
                (unsigned long)hr);
    }
    return s_part.recorder != NULL;
}

/* The parts are recorded apart and played with the context put back as it was (as the layer does its
 * gamma): what the layer has bound, and takes for bound, stays. The target is what the context has bound,
 * which the layer binds as it is set. */
static void clear_parts(uint32_t count, const VideoRect *rects, uint32_t what, uint32_t color, float z,
                        uint32_t stencil)
{
    const float rgba[4] = { (color >> 16 & 0xFF) / 255.0f, (color >> 8 & 0xFF) / 255.0f, (color & 0xFF) / 255.0f,
                            (color >> 24) / 255.0f };
    ID3D11DeviceContext *ctx = d3d8_GetD3D11Context(), *rec = s_part.recorder;
    ID3D11RenderTargetView *target = NULL;
    ID3D11DepthStencilView *depth = NULL;
    ID3D11CommandList *list = NULL;
    D3D11_VIEWPORT view;
    int writes = (what & VIDEO_CLEAR_DEPTH ? 1 : 0) | (what & VIDEO_CLEAR_STENCIL ? 2 : 0);
    uint32_t i;

    ID3D11DeviceContext_OMGetRenderTargets(ctx, 1, &target, &depth);
    ID3D11DeviceContext_UpdateSubresource(ctx, (ID3D11Resource *)s_part.color, 0, NULL, rgba, 0, 0);
    ID3D11DeviceContext_OMSetRenderTargets(rec, what & VIDEO_CLEAR_COLOR ? 1 : 0, &target, writes ? depth : NULL);
    ID3D11DeviceContext_OMSetDepthStencilState(rec, s_part.depth[writes], stencil);
    ID3D11DeviceContext_RSSetState(rec, s_part.raster);
    ID3D11DeviceContext_IASetPrimitiveTopology(rec, D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ID3D11DeviceContext_VSSetShader(rec, s_part.vertex, NULL, 0);
    ID3D11DeviceContext_PSSetShader(rec, what & VIDEO_CLEAR_COLOR ? s_part.pixel : NULL, NULL, 0);
    ID3D11DeviceContext_PSSetConstantBuffers(rec, 0, 1, &s_part.color);
    view.MinDepth = view.MaxDepth = z < 0.0f ? 0.0f : z > 1.0f ? 1.0f : z;
    for (i = 0; i < count; i++) {
        view.TopLeftX = (float)rects[i].x1;
        view.TopLeftY = (float)rects[i].y1;
        view.Width = (float)(rects[i].x2 - rects[i].x1);
        view.Height = (float)(rects[i].y2 - rects[i].y1);
        ID3D11DeviceContext_RSSetViewports(rec, 1, &view);
        ID3D11DeviceContext_Draw(rec, 3, 0);
    }
    if (SUCCEEDED(ID3D11DeviceContext_FinishCommandList(rec, FALSE, &list))) {
        ID3D11DeviceContext_ExecuteCommandList(ctx, list, TRUE);
        ID3D11CommandList_Release(list);
    }
    if (target)
        ID3D11RenderTargetView_Release(target);
    if (depth)
        ID3D11DepthStencilView_Release(depth);
}

void video_Clear(uint32_t count, const VideoRect *rects, uint32_t what, uint32_t color, float z, uint32_t stencil)
{
    if (!s_dev)
        return;
    if (count && part_make())
        clear_parts(count, rects, what, color, z, stencil);
    else
        s_dev->lpVtbl->Clear(s_dev, 0, NULL, what, (D3DCOLOR)color, z, stencil);
}

/* The layer draws the ramp over the back buffer as it presents and then puts the frame back
 * (d3d8_gamma.c). Its ramp has 16 bits a value, the console's 8. */
void video_SetGamma(const uint8_t ramp[768])
{
    D3DGAMMARAMP wide;
    int i;

    if (!s_dev)
        return;
    for (i = 0; i < 256; i++) {
        wide.red[i] = (WORD)(ramp[i] * 257);
        wide.green[i] = (WORD)(ramp[256 + i] * 257);
        wide.blue[i] = (WORD)(ramp[512 + i] * 257);
    }
    s_dev->lpVtbl->SetGammaRamp(s_dev, 0, &wide);
}

/* The console's presentation waits for the vertical blank; the host's own
 * vsync is the monitor's (144 Hz on the dev machine): the menu ran that fast.
 * So the frames are held to the rate asked. */
void video_Pace(double fps)
{
    static LARGE_INTEGER freq, next;
    static double period = 0;
    LARGE_INTEGER now;

    if (period == 0) {
        QueryPerformanceFrequency(&freq);
        period = fps > 0 ? (double)freq.QuadPart / fps : -1;
        timeBeginPeriod(1);
    }
    if (period < 0)
        return;
    QueryPerformanceCounter(&now);
    if (next.QuadPart == 0 || now.QuadPart - next.QuadPart > (LONGLONG)(period * 4)) {
        next.QuadPart = now.QuadPart + (LONGLONG)period;     /* first, or fell far behind */
        return;
    }
    while (now.QuadPart < next.QuadPart) {
        LONGLONG left_ms = (next.QuadPart - now.QuadPart) * 1000 / freq.QuadPart;
        if (left_ms > 1)
            Sleep((DWORD)(left_ms - 1));
        QueryPerformanceCounter(&now);
    }
    next.QuadPart += (LONGLONG)period;
}

/* The layer's Swap presents and pumps the window's messages. */
void video_Present(uint32_t flags)
{
    if (s_dev)
        s_dev->lpVtbl->Swap(s_dev, flags);
}

int video_Screenshot(VideoImage *image)
{
    ID3D11Texture2D *back = NULL, *staging = NULL;
    D3D11_TEXTURE2D_DESC td;
    D3D11_MAPPED_SUBRESOURCE map;
    ID3D11DeviceContext *ctx = d3d8_GetD3D11Context();
    int ok = 0;

    memset(image, 0, sizeof *image);
    if (FAILED(IDXGISwapChain_GetBuffer(d3d8_GetSwapChain(), 0, &IID_ID3D11Texture2D, (void **)&back)))
        return 0;
    ID3D11Texture2D_GetDesc(back, &td);
    td.Usage = D3D11_USAGE_STAGING;
    td.BindFlags = 0;
    td.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    td.MiscFlags = 0;
    if (SUCCEEDED(ID3D11Device_CreateTexture2D(d3d8_GetD3D11Device(), &td, NULL, &staging))) {
        ID3D11DeviceContext_CopyResource(ctx, (ID3D11Resource *)staging, (ID3D11Resource *)back);
        if (SUCCEEDED(ID3D11DeviceContext_Map(ctx, (ID3D11Resource *)staging, 0, D3D11_MAP_READ, 0, &map))) {
            image->pixels = (uint8_t *)malloc((size_t)map.RowPitch * td.Height);
            if (image->pixels) {
                memcpy(image->pixels, map.pData, (size_t)map.RowPitch * td.Height);
                image->width = td.Width;
                image->height = td.Height;
                image->pitch = map.RowPitch;
                ok = 1;
            }
            ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource *)staging, 0);
        }
        ID3D11Texture2D_Release(staging);
    }
    ID3D11Texture2D_Release(back);
    return ok;
}

int video_ReadPixel(unsigned x, unsigned y, uint32_t *value)
{
    ID3D11Texture2D *back = NULL, *staging = NULL;
    D3D11_TEXTURE2D_DESC td;
    D3D11_MAPPED_SUBRESOURCE map;
    D3D11_BOX box;
    ID3D11DeviceContext *ctx = d3d8_GetD3D11Context();

    *value = 0;
    if (FAILED(IDXGISwapChain_GetBuffer(d3d8_GetSwapChain(), 0, &IID_ID3D11Texture2D, (void **)&back)))
        return 0;
    ID3D11Texture2D_GetDesc(back, &td);
    td.Width = td.Height = 1;
    td.MipLevels = td.ArraySize = 1;
    td.SampleDesc.Count = 1;
    td.SampleDesc.Quality = 0;
    td.Usage = D3D11_USAGE_STAGING;
    td.BindFlags = 0;
    td.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    td.MiscFlags = 0;
    box.left = x;
    box.right = x + 1;
    box.top = y;
    box.bottom = y + 1;
    box.front = 0;
    box.back = 1;
    if (SUCCEEDED(ID3D11Device_CreateTexture2D(d3d8_GetD3D11Device(), &td, NULL, &staging))) {
        ID3D11DeviceContext_CopySubresourceRegion(ctx, (ID3D11Resource *)staging, 0, 0, 0, 0,
                                                  (ID3D11Resource *)back, 0, &box);
        if (SUCCEEDED(ID3D11DeviceContext_Map(ctx, (ID3D11Resource *)staging, 0, D3D11_MAP_READ, 0, &map))) {
            memcpy(value, map.pData, 4);
            ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource *)staging, 0);
        }
        ID3D11Texture2D_Release(staging);
    }
    ID3D11Texture2D_Release(back);
    return 1;
}

/* ── Textures and what is drawn to ─────────────────────────── */

/* A VideoTexture is the layer's texture, flat or cube, and a VideoDepth its
 * depth surface: the interface's names for them, never dereferenced. The
 * layer's textures keep their ID3D11Texture2D first after the interface and
 * its count (d3d8_internal.h, the same for a cube). */
typedef struct {
    void *iface;
    LONG ref_count;
    ID3D11Texture2D *d3d11_texture;
} LayerTexture;

VideoTexture *video_TextureCreate(unsigned width, unsigned height, unsigned levels, uint32_t format, int target)
{
    IDirect3DTexture8 *host = NULL;
    HRESULT hr;

    if (!s_dev)
        return NULL;
    if (target)
        hr = s_dev->lpVtbl->CreateTexture(s_dev, width, height, 1, D3DUSAGE_RENDERTARGET, (D3DFORMAT)format,
                                          D3DPOOL_DEFAULT, &host);
    else
        hr = s_dev->lpVtbl->CreateTexture(s_dev, width, height, levels, 0, (D3DFORMAT)format,
                                          D3DPOOL_MANAGED, &host);
    return SUCCEEDED(hr) ? (VideoTexture *)host : NULL;
}

void video_TextureRelease(VideoTexture *texture)
{
    IDirect3DBaseTexture8 *host = (IDirect3DBaseTexture8 *)texture;

    if (host)
        host->lpVtbl->Release(host);
}

void *video_TextureLock(VideoTexture *texture, unsigned level, int *pitch)
{
    IDirect3DTexture8 *host = (IDirect3DTexture8 *)texture;
    D3DLOCKED_RECT lr;

    if (!host || FAILED(host->lpVtbl->LockRect(host, level, &lr, NULL, 0)))
        return NULL;
    *pitch = lr.Pitch;
    return lr.pBits;
}

void video_TextureUnlock(VideoTexture *texture, unsigned level)
{
    IDirect3DTexture8 *host = (IDirect3DTexture8 *)texture;

    if (host)
        host->lpVtbl->UnlockRect(host, level);
}

int video_FormatInBlocks(uint32_t format)
{
    return d3d8_format_is_compressed((D3DFORMAT)format) != 0;
}

/* The six faces cleared to nothing: sampled off the +Z one, the cube gives
 * what the border the game keeps around what it draws would have given. */
VideoTexture *video_CubeCreate(unsigned size, uint32_t format)
{
    static const float nothing[4] = { 0 };
    IDirect3DCubeTexture8 *host = NULL;
    D3D11_TEXTURE2D_DESC td;
    D3D11_RENDER_TARGET_VIEW_DESC rd;
    ID3D11Texture2D *cube;
    int f;

    if (!s_dev || FAILED(s_dev->lpVtbl->CreateCubeTexture(s_dev, size, 1, D3DUSAGE_RENDERTARGET, (D3DFORMAT)format,
                                                          D3DPOOL_DEFAULT, &host)))
        return NULL;
    cube = ((LayerTexture *)host)->d3d11_texture;
    ID3D11Texture2D_GetDesc(cube, &td);
    memset(&rd, 0, sizeof rd);
    rd.Format = td.Format;
    rd.ViewDimension = D3D11_RTV_DIMENSION_TEXTURE2DARRAY;
    rd.Texture2DArray.ArraySize = 1;
    for (f = 0; f < 6; f++) {
        ID3D11RenderTargetView *view = NULL;

        rd.Texture2DArray.FirstArraySlice = (UINT)f;
        if (SUCCEEDED(ID3D11Device_CreateRenderTargetView(d3d8_GetD3D11Device(), (ID3D11Resource *)cube,
                                                          &rd, &view))) {
            ID3D11DeviceContext_ClearRenderTargetView(d3d8_GetD3D11Context(), view, nothing);
            ID3D11RenderTargetView_Release(view);
        }
    }
    return (VideoTexture *)host;
}

void video_CubeCopyFace(VideoTexture *cube, const VideoTexture *flat)
{
    ID3D11Texture2D *from = ((const LayerTexture *)flat)->d3d11_texture;
    ID3D11Texture2D *to = ((const LayerTexture *)cube)->d3d11_texture;

    /* the face's subresource is its number, the cube having one level */
    ID3D11DeviceContext_CopySubresourceRegion(d3d8_GetD3D11Context(), (ID3D11Resource *)to,
                                              D3DCUBEMAP_FACE_POSITIVE_Z, 0, 0, 0,
                                              (ID3D11Resource *)from, 0, NULL);
}

VideoDepth *video_DepthCreate(unsigned width, unsigned height)
{
    IDirect3DSurface8 *depth = NULL;

    if (!s_dev || FAILED(s_dev->lpVtbl->CreateDepthStencilSurface(s_dev, width, height, D3DFMT_D24S8,
                                                                  D3DMULTISAMPLE_NONE, &depth)))
        return NULL;
    return (VideoDepth *)depth;
}

void video_DepthRelease(VideoDepth *depth)
{
    IDirect3DSurface8 *host = (IDirect3DSurface8 *)depth;

    if (host)
        host->lpVtbl->Release(host);
}

int video_SetTarget(VideoTexture *color, VideoDepth *depth)
{
    IDirect3DTexture8 *host = (IDirect3DTexture8 *)color;
    IDirect3DSurface8 *surface = NULL;

    if (!s_dev)
        return 0;
    if (!host) {
        s_dev->lpVtbl->SetRenderTarget(s_dev, NULL, NULL);      /* the back buffer and its depth */
        return 1;
    }
    if (FAILED(host->lpVtbl->GetSurfaceLevel(host, 0, &surface)))
        return 0;
    s_dev->lpVtbl->SetRenderTarget(s_dev, surface, (IDirect3DSurface8 *)depth);
    surface->lpVtbl->Release(surface);
    return 1;
}

void video_SetTexture(unsigned stage, VideoTexture *texture)
{
    if (s_dev)
        s_dev->lpVtbl->SetTexture(s_dev, stage, (IDirect3DBaseTexture8 *)texture);
}

/* ── The fixed pipeline's state ────────────────────────────── */

void video_SetTransform(VideoTransform which, const float matrix[16])
{
    if (s_dev)
        s_dev->lpVtbl->SetTransform(s_dev, (D3DTRANSFORMSTATETYPE)which, (const D3DMATRIX *)matrix);
}

void video_SetViewport(const VideoViewport *viewport)
{
    s_view = *viewport;
    if (s_dev)
        s_dev->lpVtbl->SetViewport(s_dev, (const D3DVIEWPORT8 *)viewport);
}

void video_SetMaterial(const VideoMaterial *material)
{
    if (s_dev)
        s_dev->lpVtbl->SetMaterial(s_dev, (const D3DMATERIAL8 *)material);
}

void video_SetLight(uint32_t index, const VideoLight *light)
{
    if (s_dev)
        s_dev->lpVtbl->SetLight(s_dev, index, (const D3DLIGHT8 *)light);
}

void video_LightEnable(uint32_t index, int on)
{
    if (s_dev)
        s_dev->lpVtbl->LightEnable(s_dev, index, (BOOL)on);
}

void video_SetRenderState(VideoRenderState state, uint32_t value)
{
    if (s_dev)
        s_dev->lpVtbl->SetRenderState(s_dev, (D3DRENDERSTATETYPE)state, value);
}

void video_SetStageState(unsigned stage, VideoStageState state, uint32_t value)
{
    if (s_dev)
        s_dev->lpVtbl->SetTextureStageState(s_dev, (DWORD)stage, (D3DTEXTURESTAGESTATETYPE)state, value);
}

/* ── Drawing ───────────────────────────────────────────────── */

/* Vertices already on the screen go where they say in the target, with the depth they say, and only the
 * viewport's part of it is drawn on; a vertex program's too, once the viewport has placed them. That is
 * the console's: its viewport is the GPU's window clip as well, and its range of depths is clipped to for
 * neither of the two (the XDK's SetViewport, 0x00156200, SetScissors, 0x00156940, and
 * D3D_CommonSetViewport, 0x001586A0). But the layer takes such vertices to clip space by the back
 * buffer's size, whatever it draws to, and Direct3D 11 takes clip space to the viewport: in a part of the
 * target, a player's half of the screen, what they draw was moved and squashed. The viewport stays, since
 * it is what cuts them; so they go to the layer where the two together take them to their place, and
 * they are drawn with the whole range of depths. */

/* What a position on the screen is multiplied by once the viewport's corner is taken from it. */
static void view_scale(float scale[2])
{
    scale[0] = (float)d3d8_GetBackbufferWidth() / (float)s_view.width;
    scale[1] = (float)d3d8_GetBackbufferHeight() / (float)s_view.height;
}

/* The vertices as the layer needs them: these, when the viewport is the size of the back buffer and in
 * its corner. */
static const void *placed(const void *vertices, unsigned count, unsigned stride)
{
    static uint8_t *moved;
    static size_t moved_size;
    const float left = (float)s_view.x, top = (float)s_view.y;
    size_t bytes = (size_t)count * stride;
    float scale[2];
    unsigned v;

    view_scale(scale);
    if (left == 0.0f && top == 0.0f && scale[0] == 1.0f && scale[1] == 1.0f)
        return vertices;
    if (bytes > moved_size) {
        free(moved);
        moved = (uint8_t *)malloc(bytes);
        moved_size = moved ? bytes : 0;
        if (!moved)
            return vertices;
    }
    memcpy(moved, vertices, bytes);
    for (v = 0; v < count; v++) {
        float *position = (float *)(moved + (size_t)v * stride);

        position[0] = (position[0] - left) * scale[0];
        position[1] = (position[1] - top) * scale[1];
    }
    return moved;
}

/* The whole range of depths for a draw, and the viewport's own again after it. */
static void whole_depth(int whole)
{
    VideoViewport view = s_view;

    if (view.min_z == 0.0f && view.max_z == 1.0f)
        return;
    if (whole) {
        view.min_z = 0.0f;
        view.max_z = 1.0f;
    }
    s_dev->lpVtbl->SetViewport(s_dev, (const D3DVIEWPORT8 *)&view);
}

static int on_screen(void)
{
    return (s_format & VIDEO_FVF_POSITION_MASK) == VIDEO_FVF_XYZRHW;
}

/* The vertices that `count` primitives take, in order. */
static unsigned vertices_of(VideoPrimitive primitive, unsigned count)
{
    switch (primitive) {
    case VIDEO_POINTS:      return count;
    case VIDEO_LINES:       return count * 2;
    case VIDEO_LINE_STRIP:  return count + 1;
    case VIDEO_TRIANGLES:   return count * 3;
    case VIDEO_QUADS:       return count * 4;
    default:                return count + 2;       /* a strip or a fan */
    }
}

void video_SetVertexFormat(uint32_t fvf)
{
    s_format = fvf;
    if (s_dev)
        s_dev->lpVtbl->SetVertexShader(s_dev, fvf);
}

void video_Draw(VideoPrimitive primitive, unsigned count, const void *vertices, unsigned stride)
{
    int on = on_screen();

    if (!s_dev || !s_view.width || !s_view.height)
        return;
    if (on) {
        vertices = placed(vertices, vertices_of(primitive, count), stride);
        whole_depth(1);
    }
    s_dev->lpVtbl->DrawPrimitiveUP(s_dev, (D3DPRIMITIVETYPE)primitive, count, vertices, stride);
    if (on)
        whole_depth(0);
}

void video_DrawIndexed(VideoPrimitive primitive, unsigned vertex_count, unsigned count, const uint16_t *indices,
                       const void *vertices, unsigned stride)
{
    int on = on_screen();

    if (!s_dev || !s_view.width || !s_view.height)
        return;
    if (on) {
        vertices = placed(vertices, vertex_count, stride);
        whole_depth(1);
    }
    s_dev->lpVtbl->DrawIndexedPrimitiveUP(s_dev, (D3DPRIMITIVETYPE)primitive, 0, vertex_count, count, indices,
                                          D3DFMT_INDEX16, vertices, stride);
    if (on)
        whole_depth(0);
}

/* ── Vertex programs on the GPU ────────────────────────────── */

/* The program a draw runs, from the slot it runs it from and read with the selected declaration, becomes
 * a vertex shader (vertex_program_hlsl.c) the first time it is drawn, and is kept. It fetches the draw's
 * vertices from the guest's own bytes, copied into one buffer, and computes what the bridge's CPU path
 * hands the layer and what the layer's vertex shader makes of it; the pixel side is the layer's, prepared
 * as its own draws prepare it (its shaders, its combiners, its states) for the pre-transformed layout the
 * CPU path draws with. Only the vertex shader, its constants and its input are this file's.
 *
 * The game's vertices are copied as they are, each stream's range the draw reads; there is no input
 * layout, the shader reads them by byte. A fan or a quad list is drawn through indices made here in the
 * order the layer's own conversion takes (convert_fan_or_quad), indexed ones too (the layer draws the
 * first indices of those as a list). A program whose shader does not compile is left to the caller, to
 * run on the CPU. ROBOTECH_VP_GPU_DUMP=<prefix> writes each shader's HLSL, <prefix>NN.hlsl. */
#define PROGRAM_SHADERS         64
#define PROGRAM_INPUTS          16
#define PROGRAM_SLOTS           136         /* the vertex unit's program memory */
#define PROGRAM_VERTEX_BYTES    (16u * 1024u * 1024u)
#define PROGRAM_INDEX_BYTES     (4u * 1024u * 1024u)
/* the layout the layer's pixel side is prepared for: the one the CPU path draws with */
#define PROGRAM_FVF             (D3DFVF_XYZRHW | D3DFVF_DIFFUSE | D3DFVF_SPECULAR | D3DFVF_TEX4)

typedef struct {
    uint32_t words[PROGRAM_SLOTS][4];   /* from the slot it runs from to the final instruction */
    int insns;
    VertexProgramInput attr[PROGRAM_INPUTS];
    int nattr;
    ID3D11VertexShader *shader;         /* NULL: it did not compile, and is drawn on the CPU */
} ProgramShader;

static ProgramShader s_shaders[PROGRAM_SHADERS];
static int s_nshaders, s_next;              /* the next to replace once all are taken */
static ProgramShader *s_current;            /* the program drawn last, while nothing changed */
static ID3D11Buffer *s_vertices, *s_indices, *s_constants, *s_draws;
static ID3D11ShaderResourceView *s_vertices_view;
static UINT s_vertices_at, s_indices_at;
static UINT s_constants_bytes;
static int s_no_overwrite;                  /* the device maps a buffer read by shaders without discarding it */

/* The buffers every program draw uses, made at the first. Returns 0 when they cannot be, and the
 * programs stay on the CPU. */
static int program_buffers(UINT constants_bytes)
{
    static int tried;
    ID3D11Device *dev = d3d8_GetD3D11Device();
    D3D11_BUFFER_DESC bd;
    D3D11_SHADER_RESOURCE_VIEW_DESC sd;
    D3D11_FEATURE_DATA_D3D11_OPTIONS options;
    HRESULT hr;

    if (s_draws)
        return 1;
    if (tried || !dev)
        return 0;
    tried = 1;
    memset(&bd, 0, sizeof bd);
    bd.Usage = D3D11_USAGE_DYNAMIC;
    bd.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    bd.ByteWidth = PROGRAM_VERTEX_BYTES;
    bd.BindFlags = D3D11_BIND_SHADER_RESOURCE;
    bd.MiscFlags = D3D11_RESOURCE_MISC_BUFFER_ALLOW_RAW_VIEWS;
    hr = ID3D11Device_CreateBuffer(dev, &bd, NULL, &s_vertices);
    if (SUCCEEDED(hr)) {
        memset(&sd, 0, sizeof sd);
        sd.Format = DXGI_FORMAT_R32_TYPELESS;
        sd.ViewDimension = D3D11_SRV_DIMENSION_BUFFEREX;
        sd.BufferEx.NumElements = PROGRAM_VERTEX_BYTES / 4;
        sd.BufferEx.Flags = D3D11_BUFFEREX_SRV_FLAG_RAW;
        hr = ID3D11Device_CreateShaderResourceView(dev, (ID3D11Resource *)s_vertices, &sd,
                                                   &s_vertices_view);
    }
    if (SUCCEEDED(hr)) {
        bd.ByteWidth = PROGRAM_INDEX_BYTES;
        bd.BindFlags = D3D11_BIND_INDEX_BUFFER;
        bd.MiscFlags = 0;
        hr = ID3D11Device_CreateBuffer(dev, &bd, NULL, &s_indices);
    }
    if (SUCCEEDED(hr)) {
        bd.ByteWidth = constants_bytes;
        bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
        hr = ID3D11Device_CreateBuffer(dev, &bd, NULL, &s_constants);
        s_constants_bytes = constants_bytes;
    }
    if (SUCCEEDED(hr)) {
        bd.ByteWidth = (sizeof(VertexProgramDraw) + 15u) & ~15u;
        hr = ID3D11Device_CreateBuffer(dev, &bd, NULL, &s_draws);
    }
    if (FAILED(hr)) {
        fprintf(stderr, "[D3D11] vertex programs on the GPU: buffers not created (0x%08lX), run on the CPU\n",
                (unsigned long)hr);
        s_draws = NULL;
        return 0;
    }
    if (SUCCEEDED(ID3D11Device_CheckFeatureSupport(dev, D3D11_FEATURE_D3D11_OPTIONS, &options, sizeof options)))
        s_no_overwrite = options.MapNoOverwriteOnDynamicBufferSRV;
    fprintf(stderr, "[D3D11] vertex programs on the GPU%s\n",
            s_no_overwrite ? "" : " (their vertices' buffer discarded at each draw)");
    return 1;
}

/* `bytes` more of a ring buffer of `size`, mapped, at *offset; it starts over, discarded, when they do
 * not fit, or every time when `discard` is set. NULL when it cannot be mapped. */
static uint8_t *ring_map(ID3D11Buffer *b, UINT size, UINT *at, UINT bytes, int discard, UINT *offset)
{
    D3D11_MAPPED_SUBRESOURCE map;
    D3D11_MAP how = D3D11_MAP_WRITE_NO_OVERWRITE;

    if (bytes > size)
        return NULL;
    if (discard || *at + bytes > size) {
        *at = 0;
        how = D3D11_MAP_WRITE_DISCARD;
    }
    if (FAILED(ID3D11DeviceContext_Map(d3d8_GetD3D11Context(), (ID3D11Resource *)b, 0, how, 0, &map)))
        return NULL;
    *offset = *at;
    *at = (*at + bytes + 15u) & ~15u;
    return (uint8_t *)map.pData + *offset;
}

/* The shader of the program a draw runs: found by its instructions and inputs, else made. NULL when no
 * instruction from the start slot on is final, and the interpreter would run nothing either. */
static ProgramShader *program_shader(const VideoProgramDraw *d)
{
    static const char *dump = (const char *)-1;
    static const void *current_of;
    ID3DBlob *code = NULL, *errors = NULL;
    ProgramShader *g;
    char *hlsl;
    int n, i;

    if (s_current && !*d->changed && current_of == d->declaration)
        return s_current;
    for (n = 0; n < d->slots && !(d->program[n][3] & 1u); n++)
        ;
    if (n >= d->slots)
        return NULL;
    n++;
    for (i = 0; i < s_nshaders; i++) {
        g = &s_shaders[i];
        if (g->insns == n && g->nattr == d->input_count
                && !memcmp(g->words, d->program, (size_t)n * sizeof g->words[0])
                && !memcmp(g->attr, d->inputs, (size_t)g->nattr * sizeof g->attr[0]))
            goto found;
    }
    if (s_nshaders < PROGRAM_SHADERS) {
        g = &s_shaders[s_nshaders++];
    } else {
        g = &s_shaders[s_next];
        s_next = (s_next + 1) % PROGRAM_SHADERS;
        if (g->shader)
            ID3D11VertexShader_Release(g->shader);
    }
    memset(g, 0, sizeof *g);
    g->insns = n;
    memcpy(g->words, d->program, (size_t)n * sizeof g->words[0]);
    g->nattr = d->input_count;
    memcpy(g->attr, d->inputs, (size_t)g->nattr * sizeof g->attr[0]);
    /* compiled as the layer compiles its own: what has to come out as the CPU's is marked precise in the
     * HLSL, and the layer's part is left to be optimised as the layer's is */
    hlsl = vertex_program_hlsl((const uint32_t (*)[4])g->words, n, g->attr, g->nattr);
    if (hlsl && FAILED(D3DCompile(hlsl, strlen(hlsl), "vertex_program", NULL, NULL, "main", "vs_5_0", 0, 0,
                                  &code, &errors))) {
        fprintf(stderr, "[D3D11] vertex program 0x%08X from slot %u: its shader did not compile, run on the CPU\n%s",
                d->handle, d->start, errors ? (const char *)ID3D10Blob_GetBufferPointer(errors) : "");
    } else if (code && FAILED(ID3D11Device_CreateVertexShader(d3d8_GetD3D11Device(),
                                                              ID3D10Blob_GetBufferPointer(code),
                                                              ID3D10Blob_GetBufferSize(code), NULL, &g->shader))) {
        g->shader = NULL;
    }
    fprintf(stderr, "[D3D11] vertex program 0x%08X from slot %u, %d instructions: %s\n", d->handle,
            d->start, n, g->shader ? "on the GPU" : "on the CPU");
    if (dump == (const char *)-1)
        dump = getenv("ROBOTECH_VP_GPU_DUMP");
    if (dump && hlsl) {
        char path[512];
        FILE *f;

        snprintf(path, sizeof path, "%s%02d.hlsl", dump, (int)(g - s_shaders));
        f = fopen(path, "w");
        if (f) {
            fputs(hlsl, f);
            fclose(f);
        }
    }
    free(hlsl);
    if (code)
        ID3D10Blob_Release(code);
    if (errors)
        ID3D10Blob_Release(errors);
found:
    s_current = g;
    current_of = d->declaration;
    *d->changed = 0;
    return g;
}

/* The index of a fan's or a quad list's i-th vertex as a triangle list, as convert_fan_or_quad lays them. */
static uint32_t program_corner(VideoPrimitive pt, UINT i)
{
    static const uint8_t quad[6] = { 0, 1, 2, 0, 2, 3 };

    if (pt == VIDEO_TRIANGLE_FAN)
        return i % 3 ? i / 3 + i % 3 : 0;
    return 4 * (i / 6) + quad[i % 6];
}

int video_ProgramDraw(const VideoProgramDraw *draw)
{
    static ID3D11ShaderResourceView *const unbound;
    ID3D11DeviceContext *ctx = d3d8_GetD3D11Context();
    D3D11_PRIMITIVE_TOPOLOGY topology;
    uint32_t placed[VIDEO_STREAMS] = { 0 };
    UINT n, total = 0, offset, i, k;
    VertexProgramDraw *d;
    ProgramShader *g;
    ID3D11Buffer *cbs[2];
    uint8_t *dst;
    VideoPrimitive pt = draw->primitive;
    int made = pt == VIDEO_TRIANGLE_FAN || pt == VIDEO_QUADS;

    if (!s_dev || !program_buffers((UINT)draw->constant_count * 16u))
        return VIDEO_PROGRAM_NOT_RUN;
    if (!s_view.width || !s_view.height)
        return VIDEO_PROGRAM_DRAWN;         /* nothing to draw on */
    g = program_shader(draw);
    if (!g)
        return VIDEO_PROGRAM_FAILED;
    if (!g->shader)
        return VIDEO_PROGRAM_NOT_RUN;
    for (k = 0; k < VIDEO_STREAMS; k++)
        if (draw->stream[k])
            total += (draw->stream_bytes[k] + 15u) & ~15u;
    if (total > PROGRAM_VERTEX_BYTES)
        return VIDEO_PROGRAM_NOT_RUN;

    /* the vertices, a stream after another */
    dst = ring_map(s_vertices, PROGRAM_VERTEX_BYTES, &s_vertices_at, total ? total : 16u,
                   !s_no_overwrite, &offset);
    if (!dst)
        return VIDEO_PROGRAM_FAILED;
    for (k = 0, i = 0; k < VIDEO_STREAMS; k++)
        if (draw->stream[k]) {
            placed[k] = offset + i;
            memcpy(dst + i, draw->stream[k] + (size_t)(draw->first + draw->base) * draw->stride[k],
                   draw->stream_bytes[k]);
            i += (draw->stream_bytes[k] + 15u) & ~15u;
        }
    ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource *)s_vertices, 0);

    /* the constants when the game changed them, c-38 and c-37 at 1 and 0 as the CPU path sets them */
    if (*draw->constants_changed) {
        D3D11_MAPPED_SUBRESOURCE map;

        if (SUCCEEDED(ID3D11DeviceContext_Map(ctx, (ID3D11Resource *)s_constants, 0, D3D11_MAP_WRITE_DISCARD,
                                              0, &map))) {
            float (*c)[4] = (float (*)[4])map.pData;

            memcpy(c, draw->constants, s_constants_bytes);
            c[58][0] = c[58][1] = c[58][2] = c[58][3] = 1.0f;
            c[59][0] = c[59][1] = c[59][2] = c[59][3] = 0.0f;
            ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource *)s_constants, 0);
            *draw->constants_changed = 0;
        }
    }

    /* the draw's values: the viewport as the CPU path takes it, what placed() and the layer then do with
     * where it places them, the coordinate sets the bridge divides, where each stream went */
    {
        D3D11_MAPPED_SUBRESOURCE map;
        float scale[2];

        if (FAILED(ID3D11DeviceContext_Map(ctx, (ID3D11Resource *)s_draws, 0, D3D11_MAP_WRITE_DISCARD, 0, &map)))
            return VIDEO_PROGRAM_FAILED;
        d = (VertexProgramDraw *)map.pData;
        memset(d, 0, sizeof *d);
        view_scale(scale);
        d->viewport[0] = (float)s_view.x;
        d->viewport[1] = (float)s_view.y;
        d->viewport[2] = (float)s_view.width;
        d->viewport[3] = (float)s_view.height;
        d->depth[0] = s_view.min_z;
        d->depth[1] = s_view.max_z;
        d->depth[2] = scale[0];
        d->depth[3] = scale[1];
        d->screen[0] = (float)d3d8_GetBackbufferWidth();
        d->screen[1] = (float)d3d8_GetBackbufferHeight();
        for (k = 0; k < VIDEO_STAGES; k++) {
            d->texture_set[k] = draw->texture_set[k];
            d->texture_size[k][0] = draw->texture_size[k][0];
            d->texture_size[k][1] = draw->texture_size[k][1];
        }
        d->first[0] = draw->first;
        for (k = 0; k < VIDEO_STREAMS; k++) {
            d->streams[k][0] = placed[k];
            d->streams[k][1] = draw->stride[k];
        }
        ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource *)s_draws, 0);
    }

    /* the pixel side as the layer's draws make it, for the layout the CPU path draws with */
    s_dev->lpVtbl->SetVertexShader(s_dev, PROGRAM_FVF);
    d3d8_shaders_prepare_draw(PROGRAM_FVF);
    d3d8_combiners_prepare_draw();
    d3d8_states_apply();

    ID3D11DeviceContext_VSSetShader(ctx, g->shader, NULL, 0);
    ID3D11DeviceContext_IASetInputLayout(ctx, NULL);
    cbs[0] = s_constants;
    cbs[1] = s_draws;
    ID3D11DeviceContext_VSSetConstantBuffers(ctx, 0, 2, cbs);
    ID3D11DeviceContext_VSSetShaderResources(ctx, 0, 1, &s_vertices_view);
    switch (pt) {
    case VIDEO_POINTS:         n = draw->count;     topology = D3D11_PRIMITIVE_TOPOLOGY_POINTLIST;     break;
    case VIDEO_LINES:          n = draw->count * 2; topology = D3D11_PRIMITIVE_TOPOLOGY_LINELIST;      break;
    case VIDEO_LINE_STRIP:     n = draw->count + 1; topology = D3D11_PRIMITIVE_TOPOLOGY_LINESTRIP;     break;
    case VIDEO_TRIANGLE_STRIP: n = draw->count + 2; topology = D3D11_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP; break;
    case VIDEO_QUADS:          n = draw->count * 6; topology = D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST;  break;
    default:                   n = draw->count * 3; topology = D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST;  break;
    }
    ID3D11DeviceContext_IASetPrimitiveTopology(ctx, topology);
    whole_depth(1);
    if (draw->indices || made) {
        uint32_t *out = (uint32_t *)ring_map(s_indices, PROGRAM_INDEX_BYTES, &s_indices_at, n * 4u, 0,
                                             &offset);

        if (!out) {
            whole_depth(0);
            return VIDEO_PROGRAM_FAILED;
        }
        for (i = 0; i < n; i++) {
            uint32_t v = made ? program_corner(pt, i) : i;
            out[i] = draw->indices ? draw->indices[v] : v;
        }
        ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource *)s_indices, 0);
        ID3D11DeviceContext_IASetIndexBuffer(ctx, s_indices, DXGI_FORMAT_R32_UINT, 0);
        ID3D11DeviceContext_DrawIndexed(ctx, n, offset / 4u, 0);
    } else {
        ID3D11DeviceContext_Draw(ctx, n, 0);
    }
    whole_depth(0);
    ID3D11DeviceContext_VSSetShaderResources(ctx, 0, 1, &unbound);
    return VIDEO_PROGRAM_DRAWN;
}
