/**
 *    Name:        d3d11_bridge.h
 *    Description: the answers to the game's Direct3D 8 entries, which recomp_manual.c's definitions call
 *    Version:     0.2.0
 *    Created:     25-10-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    One for each of the 77 entries of the XDK's Direct3D 8 the game calls, some shared by entries that
 *    differ in a number. Each is called as the entry itself: the guest stack holds the return address
 *    and the arguments, and the answer pops them and leaves the result in eax (d3d11_bridge.c).
 */
#ifndef D3D11_BRIDGE_H
#define D3D11_BRIDGE_H

int d3d11_BridgeOn(void);           /* the screen is drawn (not ROBOTECH_D3D11=0) */
unsigned d3d11_FrameCount(void);    /* the frames presented so far */

/* The device */
void d3d11_Direct3DCreate8(void);
void d3d11_CreateDevice(void);
void d3d11_Release(void);
void d3d11_SetRenderTarget(void);
void d3d11_GetRenderTarget2(void);
void d3d11_GetDepthStencilSurface2(void);
void d3d11_SetGammaRamp(void);
void d3d11_GetGammaRamp(void);
void d3d11_Clear(void);
void d3d11_Swap(void);

/* State */
void d3d11_SetRenderStateSimple(void);
void d3d11_SetRenderState(int index);       /* SetRenderState_<state>: its D3DRS number, 136 to 165 */
void d3d11_SetTextureState(int state);      /* SetTextureState_TexCoordIndex 28, _BorderColor 29, _ColorKeyColor 30 */
void d3d11_SetTextureStateBumpEnv(void);
void d3d11_SetTransform(void);
void d3d11_SetViewport(void);
void d3d11_SetMaterial(void);
void d3d11_SetLight(void);
void d3d11_LightEnable(void);
void d3d11_SetTexture(void);

/* Shaders */
void d3d11_SetVertexShaderConstant(int count);  /* 1 or 4 constants; 0: the DWORD count on the stack */
void d3d11_CreateVertexShader(void);
void d3d11_DeleteVertexShader(void);
void d3d11_GetVertexShaderSize(void);
void d3d11_SetVertexShader(void);
void d3d11_LoadVertexShader(void);
void d3d11_SelectVertexShader(void);
void d3d11_SetVertexShaderInput(void);
void d3d11_CreatePixelShader(void);
void d3d11_SetPixelShader(void);
void d3d11_SetPixelShaderConstant(void);

/* Drawing */
void d3d11_SetStreamSource(void);
void d3d11_SetIndices(void);
void d3d11_DrawVerticesUP(void);
void d3d11_DrawVertices(void);
void d3d11_DrawIndexedVertices(void);
void d3d11_BeginPush(void);
void d3d11_EndPush(void);

/* Resources */
void d3d11_CreateTexture2(void);
void d3d11_CreateVertexBuffer2(void);
void d3d11_VertexBufferLock2(void);
void d3d11_TextureLockRect(void);
void d3d11_TextureGetSurfaceLevel2(void);
void d3d11_ResourceRelease(void);

#endif
