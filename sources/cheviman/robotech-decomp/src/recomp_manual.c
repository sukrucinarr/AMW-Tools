/**
 *    Name:        recomp_manual.c
 *    Description: hand-written overrides of recompiled functions, and the indirect-call diagnostics
 *    Version:     0.3.0
 *    Created:     25-10-2026
 *    Modified:    01-12-2026
 *    Author:      Sebastian Toyos
 *
 *    Started from xboxrecomp's templates/new-game/src/recomp_manual.c (MIT, see licenses/xboxrecomp.txt).
 *
 * This file provides:
 *   - recomp_lookup_manual()  : intercept specific Xbox VAs with hand-written code
 *   - recomp_icall_fail_log() : log when an indirect call target can't be resolved
 *   - ICALL trace ring buffer  : globals used by the RECOMP_ICALL macro
 *
 * The recomp pipeline generates an auto-dispatch table (recomp_lookup) that
 * resolves most function addresses. recomp_lookup_manual() is called FIRST,
 * giving you a chance to override any function with a custom implementation.
 *
 * Common reasons to add manual overrides:
 *   - Trace a function to understand call flow (wrap the generated version)
 *   - Fix a function the lifter translated incorrectly
 *   - Stub out a function that crashes (return early, set eax to a safe value)
 *   - Redirect a function to a native implementation (e.g., skip CRT init)
 *   - Intercept D3D/audio calls for custom rendering or sound
 */

#include <stdio.h>
#include <stdint.h>
#include <stddef.h>   /* ptrdiff_t */

#include "crt_math.h"

/* ── ICALL trace ring buffer ───────────────────────────────── */

/*
 * These globals are written by the RECOMP_ICALL macro (defined in
 * recomp_types.h) every time an indirect call is dispatched. When a
 * crash occurs, the VEH handler or recomp_icall_fail_log() can dump
 * the last 16 call targets to help you trace what happened.
 *
 * The runtime owns them: xbox_kernel defines all three in
 * src/kernel/xbox_memory_layout.c, and recomp_types.h declares them extern.
 * Declare, do not define -- a definition here as well is a duplicate symbol,
 * and a project copied from this template failed to link on all three:
 *
 *   xbox_memory_layout.obj : error LNK2005: g_icall_count already defined
 *                            in recomp_manual.obj
 */
extern volatile uint32_t g_icall_trace[16];
extern volatile uint32_t g_icall_trace_idx;
extern volatile uint64_t g_icall_count;

typedef void (*recomp_func_t)(void);

/* ── Register state (defined in xbox_memory_layout.c) ──────── */

extern uint32_t g_eax;
extern ptrdiff_t g_xbox_mem_offset;

/* ── Manual function overrides ─────────────────────────────── */

/*
 * Return a function pointer to override the given Xbox VA, or NULL
 * to fall through to the auto-generated dispatch table.
 *
 * This is called on every indirect call (RECOMP_ICALL) and every
 * direct call through the dispatch table, so keep it fast. A chain
 * of if-statements on uint32_t compiles to a simple comparison
 * sequence; for large override tables, consider a sorted array
 * with binary search.
 *
 * Examples of common override patterns:
 *
 *   // Trace wrapper: log entry/exit around the generated function
 *   extern void sub_00012345(void);
 *   static void traced_sub_00012345(void) {
 *       fprintf(stderr, "[TRACE] sub_00012345 entered, eax=0x%08X\n", g_eax);
 *       sub_00012345();
 *       fprintf(stderr, "[TRACE] sub_00012345 returned, eax=0x%08X\n", g_eax);
 *   }
 *
 *   // Stub: skip a function entirely (return 0 in eax)
 *   static void stub_00067890(void) {
 *       g_eax = 0;
 *   }
 *
 *   // Fix: replace a broken lifted function with correct C
 *   static void fixed_sub_000ABCDE(void) {
 *       // Read arguments from stack/registers per calling convention
 *       uint32_t arg1 = g_ecx;
 *       uint32_t arg2 = MEM32(g_esp + 4);
 *       // ... correct implementation ...
 *       g_eax = result;
 *   }
 */
recomp_func_t recomp_lookup_manual(uint32_t xbox_va)
{
    /*
     * TODO: Add your overrides here. Examples:
     *
     * if (xbox_va == 0x00012345) return traced_sub_00012345;
     * if (xbox_va == 0x00067890) return stub_00067890;
     * if (xbox_va == 0x000ABCDE) return fixed_sub_000ABCDE;
     */

    /* the entries of the C runtime's math tables with no function of their own */
    return crt_math_At(xbox_va);
}

/* ── Direct3D ──────────────────────────────────────────────── */

/* The 77 Direct3D 8 entries the game calls, answered on the port (d3d11_bridge.c says how, docs/d3d.md
 * has each one's contract): none calls the XDK's code, so none of it runs. The names are
 * XbSymbolDatabase's; each answer reads its arguments from the guest stack and pops them. */
#include "d3d11_bridge.h"

/* The device */

/* Direct3DCreate8 (0x00157AC0) */
void Direct3DCreate8(void)
{
    d3d11_Direct3DCreate8();
}

/* Direct3D_CreateDevice (0x00155D10) */
void Direct3D_CreateDevice(void)
{
    d3d11_CreateDevice();
}

/* D3DDevice_Release (0x00155FE0) */
void D3DDevice_Release(void)
{
    d3d11_Release();
}

/* D3DDevice_SetRenderTarget (0x00155DC0) */
void D3DDevice_SetRenderTarget(void)
{
    d3d11_SetRenderTarget();
}

/* D3DDevice_GetRenderTarget2 (0x001561C0) */
void D3DDevice_GetRenderTarget2(void)
{
    d3d11_GetRenderTarget2();
}

/* D3DDevice_GetDepthStencilSurface2 (0x001561E0) */
void D3DDevice_GetDepthStencilSurface2(void)
{
    d3d11_GetDepthStencilSurface2();
}

/* D3DDevice_SetGammaRamp (0x00155DE0) */
void D3DDevice_SetGammaRamp(void)
{
    d3d11_SetGammaRamp();
}

/* D3DDevice_GetGammaRamp (0x00155E70) */
void D3DDevice_GetGammaRamp(void)
{
    d3d11_GetGammaRamp();
}

/* D3DDevice_Clear (0x001576D0) */
void D3DDevice_Clear(void)
{
    d3d11_Clear();
}

/* D3DDevice_Swap (0x00157530) */
void D3DDevice_Swap(void)
{
    d3d11_Swap();
}

/* Transforms, the viewport, the material, lights and textures */

/* D3DDevice_SetTransform (0x00155EA0) */
void D3DDevice_SetTransform(void)
{
    d3d11_SetTransform();
}

/* D3DDevice_SetViewport (0x00156200) */
void D3DDevice_SetViewport(void)
{
    d3d11_SetViewport();
}

/* D3DDevice_SetMaterial (0x00155FB0) */
void D3DDevice_SetMaterial(void)
{
    d3d11_SetMaterial();
}

/* D3DDevice_SetLight (0x00156360) */
void D3DDevice_SetLight(void)
{
    d3d11_SetLight();
}

/* D3DDevice_LightEnable (0x00156540) */
void D3DDevice_LightEnable(void)
{
    d3d11_LightEnable();
}

/* D3DDevice_SetTexture (0x00156630) */
void D3DDevice_SetTexture(void)
{
    d3d11_SetTexture();
}

/* Render states: one entry each, the state's D3DRS number given to the answer */

/* D3DDevice_SetRenderState_Simple (0x00157B00) */
void D3DDevice_SetRenderState_Simple(void)
{
    d3d11_SetRenderStateSimple();
}

/* D3DDevice_SetRenderState_PSTextureModes (0x00157AD0) */
void D3DDevice_SetRenderState_PSTextureModes(void)
{
    d3d11_SetRenderState(136);
}

/* D3DDevice_SetRenderState_VertexBlend (0x00158310) */
void D3DDevice_SetRenderState_VertexBlend(void)
{
    d3d11_SetRenderState(137);
}

/* D3DDevice_SetRenderState_FogColor (0x00157E80) */
void D3DDevice_SetRenderState_FogColor(void)
{
    d3d11_SetRenderState(138);
}

/* D3DDevice_SetRenderState_FillMode (0x001581F0) */
void D3DDevice_SetRenderState_FillMode(void)
{
    d3d11_SetRenderState(139);
}

/* D3DDevice_SetRenderState_BackFillMode (0x00158240) */
void D3DDevice_SetRenderState_BackFillMode(void)
{
    d3d11_SetRenderState(140);
}

/* D3DDevice_SetRenderState_TwoSidedLighting (0x001582A0) */
void D3DDevice_SetRenderState_TwoSidedLighting(void)
{
    d3d11_SetRenderState(141);
}

/* D3DDevice_SetRenderState_NormalizeNormals (0x00157F80) */
void D3DDevice_SetRenderState_NormalizeNormals(void)
{
    d3d11_SetRenderState(142);
}

/* D3DDevice_SetRenderState_ZEnable (0x00158F10) */
void D3DDevice_SetRenderState_ZEnable(void)
{
    d3d11_SetRenderState(143);
}

/* D3DDevice_SetRenderState_StencilEnable (0x00158FA0) */
void D3DDevice_SetRenderState_StencilEnable(void)
{
    d3d11_SetRenderState(144);
}

/* D3DDevice_SetRenderState_StencilFail (0x00159030) */
void D3DDevice_SetRenderState_StencilFail(void)
{
    d3d11_SetRenderState(145);
}

/* D3DDevice_SetRenderState_FrontFace (0x00157F40) */
void D3DDevice_SetRenderState_FrontFace(void)
{
    d3d11_SetRenderState(146);
}

/* D3DDevice_SetRenderState_CullMode (0x00157ED0) */
void D3DDevice_SetRenderState_CullMode(void)
{
    d3d11_SetRenderState(147);
}

/* D3DDevice_SetRenderState_TextureFactor (0x00157FC0) */
void D3DDevice_SetRenderState_TextureFactor(void)
{
    d3d11_SetRenderState(148);
}

/* D3DDevice_SetRenderState_ZBias (0x00158110) */
void D3DDevice_SetRenderState_ZBias(void)
{
    d3d11_SetRenderState(149);
}

/* D3DDevice_SetRenderState_LogicOp (0x00158190) */
void D3DDevice_SetRenderState_LogicOp(void)
{
    d3d11_SetRenderState(150);
}

/* D3DDevice_SetRenderState_EdgeAntiAlias (0x00157E00) */
void D3DDevice_SetRenderState_EdgeAntiAlias(void)
{
    d3d11_SetRenderState(151);
}

/* D3DDevice_SetRenderState_MultiSampleAntiAlias (0x00159290) */
void D3DDevice_SetRenderState_MultiSampleAntiAlias(void)
{
    d3d11_SetRenderState(152);
}

/* D3DDevice_SetRenderState_MultiSampleMask (0x00159310) */
void D3DDevice_SetRenderState_MultiSampleMask(void)
{
    d3d11_SetRenderState(153);
}

/* D3DDevice_SetRenderState_MultiSampleMode (0x00159210) */
void D3DDevice_SetRenderState_MultiSampleMode(void)
{
    d3d11_SetRenderState(154);
}

/* D3DDevice_SetRenderState_MultiSampleRenderTargetMode (0x00159250) */
void D3DDevice_SetRenderState_MultiSampleRenderTargetMode(void)
{
    d3d11_SetRenderState(155);
}

/* D3DDevice_SetRenderState_ShadowFunc (0x00157E40) */
void D3DDevice_SetRenderState_ShadowFunc(void)
{
    d3d11_SetRenderState(156);
}

/* D3DDevice_SetRenderState_LineWidth (0x00158020) */
void D3DDevice_SetRenderState_LineWidth(void)
{
    d3d11_SetRenderState(157);
}

/* D3DDevice_SetRenderState_SampleAlpha (0x00159360) */
void D3DDevice_SetRenderState_SampleAlpha(void)
{
    d3d11_SetRenderState(158);
}

/* D3DDevice_SetRenderState_Dxt1NoiseEnable (0x00158090) */
void D3DDevice_SetRenderState_Dxt1NoiseEnable(void)
{
    d3d11_SetRenderState(159);
}

/* D3DDevice_SetRenderState_YuvEnable (0x001590A0) */
void D3DDevice_SetRenderState_YuvEnable(void)
{
    d3d11_SetRenderState(160);
}

/* D3DDevice_SetRenderState_OcclusionCullEnable (0x001590D0) */
void D3DDevice_SetRenderState_OcclusionCullEnable(void)
{
    d3d11_SetRenderState(161);
}

/* D3DDevice_SetRenderState_StencilCullEnable (0x00159140) */
void D3DDevice_SetRenderState_StencilCullEnable(void)
{
    d3d11_SetRenderState(162);
}

/* D3DDevice_SetRenderState_RopZCmpAlwaysRead (0x001591B0) */
void D3DDevice_SetRenderState_RopZCmpAlwaysRead(void)
{
    d3d11_SetRenderState(163);
}

/* D3DDevice_SetRenderState_RopZRead (0x001591D0) */
void D3DDevice_SetRenderState_RopZRead(void)
{
    d3d11_SetRenderState(164);
}

/* D3DDevice_SetRenderState_DoNotCullUncompressed (0x001591F0) */
void D3DDevice_SetRenderState_DoNotCullUncompressed(void)
{
    d3d11_SetRenderState(165);
}

/* Texture-stage states: the state's D3DTSS number */

/* D3DDevice_SetTextureState_TexCoordIndex (0x00158360) */
void D3DDevice_SetTextureState_TexCoordIndex(void)
{
    d3d11_SetTextureState(28);
}

/* D3DDevice_SetTextureState_BorderColor (0x001584E0) */
void D3DDevice_SetTextureState_BorderColor(void)
{
    d3d11_SetTextureState(29);
}

/* D3DDevice_SetTextureState_ColorKeyColor (0x00158520) */
void D3DDevice_SetTextureState_ColorKeyColor(void)
{
    d3d11_SetTextureState(30);
}

/* D3DDevice_SetTextureState_BumpEnv (0x00158470) */
void D3DDevice_SetTextureState_BumpEnv(void)
{
    d3d11_SetTextureStateBumpEnv();
}

/* Shaders */

/* D3DDevice_SetVertexShaderConstant1 (0x001599F0) */
void D3DDevice_SetVertexShaderConstant1(void)
{
    d3d11_SetVertexShaderConstant(1);
}

/* D3DDevice_SetVertexShaderConstant4 (0x00159A50) */
void D3DDevice_SetVertexShaderConstant4(void)
{
    d3d11_SetVertexShaderConstant(4);
}

/* D3DDevice_SetVertexShaderConstantNotInline (0x00159BE0) */
void D3DDevice_SetVertexShaderConstantNotInline(void)
{
    d3d11_SetVertexShaderConstant(0);
}

/* D3DDevice_CreateVertexShader (0x001598B0) */
void D3DDevice_CreateVertexShader(void)
{
    d3d11_CreateVertexShader();
}

/* D3DDevice_DeleteVertexShader (0x00159EF0) */
void D3DDevice_DeleteVertexShader(void)
{
    d3d11_DeleteVertexShader();
}

/* D3DDevice_GetVertexShaderSize (0x00159D90) */
void D3DDevice_GetVertexShaderSize(void)
{
    d3d11_GetVertexShaderSize();
}

/* D3DDevice_SetVertexShader (0x0015A010) */
void D3DDevice_SetVertexShader(void)
{
    d3d11_SetVertexShader();
}

/* D3DDevice_LoadVertexShader (0x00159CB0) */
void D3DDevice_LoadVertexShader(void)
{
    d3d11_LoadVertexShader();
}

/* D3DDevice_SelectVertexShader (0x00159D10) */
void D3DDevice_SelectVertexShader(void)
{
    d3d11_SelectVertexShader();
}

/* D3DDevice_SetVertexShaderInput (0x0015A170) */
void D3DDevice_SetVertexShaderInput(void)
{
    d3d11_SetVertexShaderInput();
}

/* D3DDevice_CreatePixelShader (0x0015AD90) */
void D3DDevice_CreatePixelShader(void)
{
    d3d11_CreatePixelShader();
}

/* D3DDevice_SetPixelShader (0x0015ADE0) */
void D3DDevice_SetPixelShader(void)
{
    d3d11_SetPixelShader();
}

/* D3DDevice_SetPixelShaderConstant (0x0015AFE0) */
void D3DDevice_SetPixelShaderConstant(void)
{
    d3d11_SetPixelShaderConstant();
}

/* Drawing */

/* D3DDevice_SetStreamSource (0x00159C20) */
void D3DDevice_SetStreamSource(void)
{
    d3d11_SetStreamSource();
}

/* D3DDevice_SetIndices (0x001567B0) */
void D3DDevice_SetIndices(void)
{
    d3d11_SetIndices();
}

/* D3DDevice_DrawVerticesUP (0x0015A3B0) */
void D3DDevice_DrawVerticesUP(void)
{
    d3d11_DrawVerticesUP();
}

/* D3DDevice_DrawVertices (0x0015A510) */
void D3DDevice_DrawVertices(void)
{
    d3d11_DrawVertices();
}

/* D3DDevice_DrawIndexedVertices (0x0015A5B0) */
void D3DDevice_DrawIndexedVertices(void)
{
    d3d11_DrawIndexedVertices();
}

/* D3DDevice_BeginPush_4 (0x00155CC0) */
void D3DDevice_BeginPush_4(void)
{
    d3d11_BeginPush();
}

/* D3DDevice_EndPush (0x00155720) */
void D3DDevice_EndPush(void)
{
    d3d11_EndPush();
}

/* Resources */

/* D3DDevice_CreateTexture2 (0x0015A9C0) */
void D3DDevice_CreateTexture2(void)
{
    d3d11_CreateTexture2();
}

/* D3DDevice_CreateVertexBuffer2 (0x0015ACF0) */
void D3DDevice_CreateVertexBuffer2(void)
{
    d3d11_CreateVertexBuffer2();
}

/* D3DVertexBuffer_Lock2 (0x0015AD40) */
void D3DVertexBuffer_Lock2(void)
{
    d3d11_VertexBufferLock2();
}

/* D3DTexture_LockRect (0x0015A990) */
void D3DTexture_LockRect(void)
{
    d3d11_TextureLockRect();
}

/* D3DTexture_GetSurfaceLevel2 (0x0015A940) */
void D3DTexture_GetSurfaceLevel2(void)
{
    d3d11_TextureGetSurfaceLevel2();
}

/* D3DResource_Release (0x0015AC30) */
void D3DResource_Release(void)
{
    d3d11_ResourceRelease();
}

/* ── XInput ────────────────────────────────────────────────── */

#include "input_bridge.h"

/* The ten entries of XAPI's USB side the game calls (the pads, the memory
 * units), answered on the host (input_bridge.c says how). That part of XAPI
 * is out of the build (CMakeLists.txt, ROBOTECH_XDK_OUT): none of its
 * functions runs. */

/* XInitDevices (0x00187543), and the jump to it the game calls (0x00188255) */
void XInitDevices(void)
{
    input_XInitDevices();
}

void xapi_XInitDevicesThunk(void)
{
    input_XInitDevices();
}

/* The memory unit driver's static constructor (0x00188766), which the C
 * runtime's start-up calls from its table. */
void xapi_MU_InitDriverObject(void)
{
    input_StaticConstructor();
}

/* XGetDevices (0x0018825A) */
void XGetDevices(void)
{
    input_XGetDevices();
}

/* XGetDeviceChanges (0x0018827C) */
void XGetDeviceChanges(void)
{
    input_XGetDeviceChanges();
}

/* XInputOpen (0x00187F4F) */
void XInputOpen(void)
{
    input_XInputOpen();
}

/* XInputClose (0x00187FA5) */
void XInputClose(void)
{
    input_XInputClose();
}

/* XInputGetCapabilities (0x00187FB1) */
void xapi_XInputGetCapabilities(void)
{
    input_XInputGetCapabilities();
}

/* XInputGetState (0x0018818E) */
void xapi_XInputGetState(void)
{
    input_XInputGetState();
}

/* XInputSetState (0x001881FD): the rumble to the host's pads. Named XInputSetState, as it was, it took the
 * place of Windows' in the link: xboxrecomp's call of Windows' came back here, without end, and the game
 * ended as it loaded a level with a pad plugged in while it ran (tools/symbols.py, HOST_NAMES). */
void xapi_XInputSetState(void)
{
    input_XInputSetState();
}

/* XMountMUA (0x0018879E) */
void XMountMUA(void)
{
    input_XMountMUA();
}

/* XUnmountMU (0x001888D0) */
void XUnmountMU(void)
{
    input_XUnmountMU();
}

/* ── The clock ─────────────────────────────────────────────── */

#include "clock_bridge.h"

/* QueryPerformanceCounter (0x0014E5BE): tied to the frames while
 * ROBOTECH_VIRTUAL_CLOCK=1 (clock_bridge.c), the game's own otherwise. */
extern void xapi_QueryPerformanceCounter_gen(void);

void xapi_QueryPerformanceCounter(void)
{
    if (clock_Virtual())
        clock_QueryPerformanceCounter();
    else
        xapi_QueryPerformanceCounter_gen();
}

/* GetSystemTimeAsFileTime (0x0014E562): the date, which time() and the save
 * stamps read, tied to the frames too while the clock is virtual. */
extern void xapi_GetSystemTimeAsFileTime_gen(void);

void xapi_GetSystemTimeAsFileTime(void)
{
    if (clock_Virtual())
        clock_GetSystemTimeAsFileTime();
    else
        xapi_GetSystemTimeAsFileTime_gen();
}

/* GetTickCount (0x0014E6E6): the milliseconds of the frames while the clock
 * is virtual. */
extern void xapi_GetTickCount_gen(void);

void xapi_GetTickCount(void)
{
    if (clock_Virtual())
        clock_GetTickCount();
    else
        xapi_GetTickCount_gen();
}

/* QueryPerformanceFrequency (0x0014E5CF): the console's counter rate, a
 * constant. */
void xapi_QueryPerformanceFrequency(void)
{
    clock_QueryPerformanceFrequency();
}

/* ── XAPI ──────────────────────────────────────────────────── */

#include "xapi_bridge.h"

/* The entries of the XDK's XAPI the game calls, answered on the port's system
 * interface (xapi_bridge.c says how, src/sys/ is the interface). XAPI itself
 * stays in the build: its threads, its heap and its start are still reached
 * by the movie player, the C runtime and Direct3D (PENDING, "XAPI, the
 * rest"). */

/* The files. What CreateFileA opens has a handle of the port's own, which the
 * kernel layer under the XDK's code does not know: so every entry that takes
 * a file handle is here. */

/* CreateFileA (0x0014E2AF) */
void xapi_CreateFileA(void)
{
    xapi_bridge_CreateFileA();
}

/* ReadFile (0x0014DDA0) */
void xapi_ReadFile(void)
{
    xapi_bridge_ReadFile();
}

/* WriteFile (0x0014DE8D): wrapped, not answered whole. The XDK's
 * XCreateSaveGame opens a new save game's SaveMeta.xbx with the kernel's
 * NtCreateFile itself and writes it through here, so a handle of the kernel
 * layer's still arrives and only the XDK's body can pass it on. It goes when
 * XCreateSaveGame is answered. */
extern void xapi_WriteFile_gen(void);

void xapi_WriteFile(void)
{
    if (xapi_PortHandle())
        xapi_bridge_WriteFile();
    else
        xapi_WriteFile_gen();
}

/* SetFilePointer (0x0014DFE7) */
void xapi_SetFilePointer(void)
{
    xapi_bridge_SetFilePointer();
}

/* GetFileSize (0x0014E274) */
void xapi_GetFileSize(void)
{
    xapi_bridge_GetFileSize();
}

/* GetFileSizeEx (0x0014E236) */
void xapi_GetFileSizeEx(void)
{
    xapi_bridge_GetFileSizeEx();
}

/* GetFileTime (0x0014E1A9) */
void xapi_GetFileTime(void)
{
    xapi_bridge_GetFileTime();
}

/* CancelIo (0x0014E461) */
void xapi_CancelIo(void)
{
    xapi_bridge_CancelIo();
}

/* GetOverlappedResult (0x00013B64) */
void xapi_GetOverlappedResult(void)
{
    xapi_bridge_GetOverlappedResult();
}

/* CreateEventA (0x0001611E): wrapped, not answered whole. The game's events
 * go in the OVERLAPPED of its reads and are the port's; the movie player
 * makes one too and its thread waits on it with the XDK's
 * WaitForSingleObject, so that one has to be the kernel layer's. It goes when
 * the movie player does. */
extern void xapi_CreateEventA_gen(void);

void xapi_CreateEventA(void)
{
    if (xapi_KernelEvent())
        xapi_CreateEventA_gen();
    else
        xapi_bridge_CreateEventA();
}

/* CloseHandle (0x00013BCA): wrapped, not answered whole. It closes the
 * port's files and events, told by their range; every other handle is the
 * kernel layer's (the movie player's threads, events and mutexes, the
 * searches and the SaveMeta.xbx of XAPI's own save game functions) and only
 * the XDK's body can close it. It goes when those do. */
extern void xapi_CloseHandle_gen(void);

void xapi_CloseHandle(void)
{
    if (xapi_PortHandle())
        xapi_bridge_CloseHandle();
    else
        xapi_CloseHandle_gen();
}

/* XapiTouchDirectoryTimestamp (0x0014F244), inside XAPI: its XCreateSaveGame
 * stamps a save game opened again with it. The XDK's opens the directory
 * with CreateFileA and hands that handle to the kernel, which a handle of
 * the port's cannot be; so the port answers the function. */
void xapi_XapiTouchDirectoryTimestamp(void)
{
    xapi_bridge_TouchDirectoryTimestamp();
}

/* The last error: every reader and writer goes through these two. */

/* GetLastError (0x00013AF7) */
void xapi_GetLastError(void)
{
    xapi_bridge_GetLastError();
}

/* SetLastError (0x00013B1F) */
void xapi_SetLastError(void)
{
    xapi_bridge_SetLastError();
}

/* The strings. */

/* lstrcpyA (0x00013211) */
void xapi_lstrcpyA(void)
{
    xapi_bridge_lstrcpyA();
}

/* lstrcpynA (0x0001324F) */
void xapi_lstrcpynA(void)
{
    xapi_bridge_lstrcpynA();
}

/* lstrcatA (0x000132B4) */
void xapi_lstrcatA(void)
{
    xapi_bridge_lstrcatA();
}

/* wsprintfW (0x0014E57F) */
void xapi_wsprintfW(void)
{
    xapi_bridge_wsprintfW();
}

/* FileTimeToSystemTime (0x0014E6EE) */
void xapi_FileTimeToSystemTime(void)
{
    xapi_bridge_FileTimeToSystemTime();
}

/* GetLocalTime (0x0014EB8A): the host's local time. */
void xapi_GetLocalTime(void)
{
    xapi_bridge_GetLocalTime();
}

/* FileTimeToLocalFileTime (0x0014EC09) */
void xapi_FileTimeToLocalFileTime(void)
{
    xapi_bridge_FileTimeToLocalFileTime();
}

/* The disk and the memory units. */

/* XSetFileCacheSize (0x0014E592) */
void xapi_XSetFileCacheSize(void)
{
    xapi_bridge_XSetFileCacheSize();
}

/* XGetDiskClusterSizeA (0x00014443) */
void xapi_XGetDiskClusterSizeA(void)
{
    xapi_bridge_XGetDiskClusterSizeA();
}

/* GetDiskFreeSpaceExA (0x00013FC2) */
void xapi_GetDiskFreeSpaceExA(void)
{
    xapi_bridge_GetDiskFreeSpaceExA();
}

/* XMUNameFromDriveLetter (0x000144E2) */
void XMUNameFromDriveLetter(void)
{
    xapi_bridge_XMUNameFromDriveLetter();
}

/* ── DirectSound ───────────────────────────────────────────── */

#include "dsound_bridge.h"

/* The 29 DirectSound entries the game and its Bink call, answered on the host
 * (dsound_bridge.c says how). The XDK's DirectSound is out of the build
 * (CMakeLists.txt, ROBOTECH_XDK_OUT): none of its functions runs. */

/* The library's four static constructors (0x001691AD, 0x001691B8, 0x0016D676,
 * 0x0016D681), which the C runtime's start-up calls from its table. */
void DirectSound_CMemoryManager_InitPoolMemoryUsage(void)
{
    dsound_StaticConstructor();
}

void DirectSound_CMemoryManager_InitPhysicalMemoryUsage(void)
{
    dsound_StaticConstructor();
}

void DirectSound_CMcpxSlopMemoryHeap_InitAvailable(void)
{
    dsound_StaticConstructor();
}

void DirectSound_CMcpxSlopMemoryHeap_InitUsed(void)
{
    dsound_StaticConstructor();
}

/* IDirectSound_Release (0x00167453) */
void IDirectSound_Release(void)
{
    dsound_IDirectSound_Release();
}

/* IDirectSoundBuffer_Unlock (0x00167469) */
void IDirectSoundBuffer_Unlock(void)
{
    dsound_IDirectSoundBuffer_Unlock();
}

/* IDirectSoundBuffer_Release (0x0016746E) */
void IDirectSoundBuffer_Release(void)
{
    dsound_IDirectSoundBuffer_Release();
}

/* DirectSoundUseLightHRTF (0x00167484) */
void DirectSoundUseLightHRTF(void)
{
    dsound_DirectSoundUseLightHRTF();
}

/* IDirectSound_DownloadEffectsImage (0x00167D4A) */
void IDirectSound_DownloadEffectsImage(void)
{
    dsound_IDirectSound_DownloadEffectsImage();
}

/* IDirectSoundBuffer_SetVolume (0x00167D71) */
void IDirectSoundBuffer_SetVolume(void)
{
    dsound_IDirectSoundBuffer_SetVolume();
}

/* IDirectSoundBuffer_SetHeadroom (0x00167D8D) */
void IDirectSoundBuffer_SetHeadroom(void)
{
    dsound_IDirectSoundBuffer_SetHeadroom();
}

/* IDirectSoundBuffer_SetMixBins (0x00167DA9) */
void IDirectSoundBuffer_SetMixBins(void)
{
    dsound_IDirectSoundBuffer_SetMixBins();
}

/* IDirectSoundBuffer_SetMixBinVolumes_8 (0x00167DC5) */
void IDirectSoundBuffer_SetMixBinVolumes_8(void)
{
    dsound_IDirectSoundBuffer_SetMixBinVolumes_8();
}

/* IDirectSoundBuffer_Play (0x00167DE1) */
void IDirectSoundBuffer_Play(void)
{
    dsound_IDirectSoundBuffer_Play();
}

/* IDirectSoundBuffer_Stop (0x00167E05) */
void IDirectSoundBuffer_Stop(void)
{
    dsound_IDirectSoundBuffer_Stop();
}

/* IDirectSoundBuffer_GetStatus (0x00167E1D) */
void IDirectSoundBuffer_GetStatus(void)
{
    dsound_IDirectSoundBuffer_GetStatus();
}

/* IDirectSoundBuffer_GetCurrentPosition (0x00167E39) */
void IDirectSoundBuffer_GetCurrentPosition(void)
{
    dsound_IDirectSoundBuffer_GetCurrentPosition();
}

/* IDirectSoundBuffer_SetCurrentPosition (0x00167E59) */
void IDirectSoundBuffer_SetCurrentPosition(void)
{
    dsound_IDirectSoundBuffer_SetCurrentPosition();
}

/* IDirectSoundBuffer_Lock (0x00167E75) */
void IDirectSoundBuffer_Lock(void)
{
    dsound_IDirectSoundBuffer_Lock();
}

/* DirectSoundDoWork (0x00167EA5) */
void DirectSoundDoWork(void)
{
    dsound_DirectSoundDoWork();
}

/* IDirectSound_CommitDeferredSettings (0x001684CA) */
void IDirectSound_CommitDeferredSettings(void)
{
    dsound_IDirectSound_CommitDeferredSettings();
}

/* IDirectSoundBuffer_SetFrequency (0x001684E2) */
void IDirectSoundBuffer_SetFrequency(void)
{
    dsound_IDirectSoundBuffer_SetFrequency();
}

/* IDirectSoundBuffer_SetMaxDistance (0x001684FE) */
void IDirectSoundBuffer_SetMaxDistance(void)
{
    dsound_IDirectSoundBuffer_SetMaxDistance();
}

/* IDirectSoundBuffer_SetMinDistance (0x00168522) */
void IDirectSoundBuffer_SetMinDistance(void)
{
    dsound_IDirectSoundBuffer_SetMinDistance();
}

/* IDirectSoundBuffer_SetPosition (0x00168546) */
void IDirectSoundBuffer_SetPosition(void)
{
    dsound_IDirectSoundBuffer_SetPosition();
}

/* IDirectSoundBuffer_SetI3DL2Source (0x0016857B) */
void IDirectSoundBuffer_SetI3DL2Source(void)
{
    dsound_IDirectSoundBuffer_SetI3DL2Source();
}

/* IDirectSoundBuffer_SetPlayRegion (0x0016859B) */
void IDirectSoundBuffer_SetPlayRegion(void)
{
    dsound_IDirectSoundBuffer_SetPlayRegion();
}

/* IDirectSound_SetOrientation (0x00168A34) */
void IDirectSound_SetOrientation(void)
{
    dsound_IDirectSound_SetOrientation();
}

/* IDirectSound_SetPosition (0x00168A7E) */
void IDirectSound_SetPosition(void)
{
    dsound_IDirectSound_SetPosition();
}

/* IDirectSoundBuffer_SetBufferData (0x00168AB3) */
void IDirectSoundBuffer_SetBufferData(void)
{
    dsound_IDirectSoundBuffer_SetBufferData();
}

/* IDirectSound_CreateSoundBuffer (0x00168D17) */
void IDirectSound_CreateSoundBuffer(void)
{
    dsound_IDirectSound_CreateSoundBuffer();
}

/* DirectSoundCreate (0x00168ED1) */
void DirectSoundCreate(void)
{
    dsound_DirectSoundCreate();
}

/* DirectSoundCreateBuffer (0x00168F18) */
void DirectSoundCreateBuffer(void)
{
    dsound_DirectSoundCreateBuffer();
}

/* ── ICALL failure logging ─────────────────────────────────── */

/*
 * Called when RECOMP_ICALL cannot resolve a target address.
 * This usually means one of:
 *   - A vtable dispatch to an address not in the dispatch table
 *   - A function pointer loaded from uninitialized or corrupt memory
 *   - A kernel thunk address that the bridge doesn't handle
 *
 * During early bring-up you will see many of these. Most are harmless
 * (the ICALL macro pops the dummy return address and continues).
 * Focus on the ones that cause crashes or incorrect behavior.
 */
void recomp_icall_fail_log(uint32_t va)
{
    fprintf(stderr, "[ICALL] Failed to resolve VA 0x%08X (total calls: %llu)\n",
            va, (unsigned long long)g_icall_count);

    /* Dump last 16 call targets from the ring buffer */
    fprintf(stderr, "  Recent ICALL targets:\n");
    for (int i = 0; i < 16; i++) {
        int idx = (g_icall_trace_idx - 16 + i) & 15;
        if (g_icall_trace[idx])
            fprintf(stderr, "    [%2d] 0x%08X\n", i, g_icall_trace[idx]);
    }
    fflush(stderr);
}

/* An indirect call whose target is not code: a null or wild function pointer.
 *
 * Skipping these is right -- calling a data address is worse -- but skipping
 * them *silently* is not. They almost always arrive inside a loop, so the
 * symptom is a hang with no output rather than a diagnosable null vtable call.
 *
 * Rate-limited per address: a spin can produce millions of these, and the
 * useful information is which addresses occur, not how often.
 */
void recomp_icall_not_code_log(uint32_t va)
{
    enum { SLOTS = 16 };
    static uint32_t seen[SLOTS];
    static uint64_t hits[SLOTS];
    static int count;
    int i;

    for (i = 0; i < count; i++)
        if (seen[i] == va)
            break;
    if (i == count) {
        if (count == SLOTS)
            return;
        seen[count] = va;
        hits[count] = 0;
        count++;
    }
    hits[i]++;
    /* Report at 1, 10, 100, 1000 ... rather than once. A single line says a
     * wild pointer was skipped; the progression says it is being skipped in a
     * loop, which is the difference between a curiosity and the reason the
     * title is hung. */
    {
        uint64_t n = hits[i];
        while (n >= 10 && n % 10 == 0)
            n /= 10;
        if (n != 1)
            return;
    }
    fprintf(stderr, "[ICALL] target 0x%08X is not code -- skipped %llu time(s) "
                    "(null or wild function pointer, at call #%llu)\n",
            va, (unsigned long long)hits[i],
            (unsigned long long)g_icall_count);
    fflush(stderr);
}

/* ── The port's fixes of the game's own bugs ─────────────────────────────── */

#include "port_fixes.h"

/* StorageDeviceReadSaveGame (0x0012E4B0): a save's record checked as it comes
 * in, while ROBOTECH_FIX_SAVE_NAME is on (port_fixes.c says why). */
extern void StorageDeviceReadSaveGame_gen(void);

void StorageDeviceReadSaveGame(void)
{
    port_StorageDeviceReadSaveGame(StorageDeviceReadSaveGame_gen);
}

/* ── Untranslated instructions ───────────────────────────────────────────
 *
 * The lifter emits RECOMP_UNIMPL(text, va) at every instruction it has no
 * translation for, in place of the bare comment it used to leave. The
 * instruction is still a no-op; this only stops the omission being silent.
 * RECOMP_UNIMPL_TRAP=1 aborts at the first hit, at the guest address of the
 * cause rather than wherever the damage surfaces. */
#include <stdlib.h>

void recomp_unimpl(const char *text, uint32_t va)
{
    static int printed;
    const char *trap = getenv("RECOMP_UNIMPL_TRAP");
    int stop = trap && *trap && *trap != '0';

    if (printed < 50 || stop) {
        printed++;
        fprintf(stderr,
                "[UNIMPL] untranslated instruction REACHED: `%s` at 0x%08X"
                " (a no-op; set RECOMP_UNIMPL_TRAP=1 to stop here)\n",
                text, va);
        fflush(stderr);
    }
    if (stop) abort();
}
