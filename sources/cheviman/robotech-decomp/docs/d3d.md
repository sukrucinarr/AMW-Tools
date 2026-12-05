# Direct3D in Robotech: Battlecry

How the title uses Direct3D, and how the port answers it: the XDK's Direct3D 8, statically
linked into the XBE, is replaced at the API the game calls (its 77 entries answered by hand,
none of its code run) and drawn through the port's video interface. Addresses are guest VAs
in `default.xbe` (TM-002, XDK 4721, D3D8 not LTCG).

## Where the names come from

`tools/console/xbox/tools/xdk_symbols.py` turns an XbSymbolDatabase scan of the XBE into
`symbols/xdk_symbols.json`; `tools/apply_names.py` writes the function names into
the disassembly before recompiling (pipeline step `names`), together with the
hand-given ones in `symbols/names.json`.

| Section | Functions found | Named by XbSymbolDatabase |
|---|---:|---:|
| D3D | 251 | 115 |
| DSOUND | 360 | 86 |
| XPP | 233 | 15 |
| .text (XAPI, CRT pieces) | 5,556 | 33 |

The unnamed D3D functions are library internals; every D3D entry the game calls
has a name (one, `Direct3DCreate8`, given by hand: `mov eax, 1; ret 4`).

## The device

- Created once, in `vcScreenInit` (`src/game/engine/screen.c`), from presentation parameters the game
  builds at `0x002BE060`: 640x480, `D3DFMT_X8R8G8B8` (7), two back buffers, `MultiSampleType` 0x1121 (two
  samples: a back buffer twice the screen's width), auto depth `D3DFMT_D24S8` (0x2A), behaviour flags
  0x10 (`D3DCREATE_PUREDEVICE`). Then the gamma ramp, and clear + `D3DDevice_Swap` twice to blank both
  buffers.
- The game keeps the device pointer `Direct3D_CreateDevice` hands it and only tests it against zero. It is
  the address of the XDK's own device object, `0x00163EF0`; nothing is kept there any more.
- Of Direct3D's data the game touches three things by itself, all written by code the XDK's headers
  inlined into it (below): `D3D__TextureState`, `D3D__RenderState` from index 92 up and
  `D3D__DirtyFlags`. It never reads the device object nor `D3D_g_pDevice` (`0x00166B48`).

## D3D inlined into the engine

The XDK headers inline part of D3D into the title. 28 engine functions (about 24 KB, the largest at
`0x0012CEC0`, `0x00142550`, `0x00118980`, `0x001271E0`) write D3D's own globals instead of calling it:

- `D3D__TextureState` (`0x00166B58`, 32 states of 4 bytes for each of 4 stages) and `D3D__RenderState`
  (`0x00166D58`, 166 states; the game writes from `0x00166EC8`, index 92, the deferred ones): stored
  for D3D to send at the next draw.
- `D3D__DirtyFlags` (`0x00166B54`): a mask the same code ORs bits into after each store. Only the XDK
  read it; the port does not.
- The simple render states (index below 92) are not stored by that code: it calls
  `D3DDevice_SetRenderState_Simple(Method, Value)`, which takes an NV2A method, not a
  `D3DRENDERSTATETYPE`. The XDK only sends them; whoever answers the entry has to keep them.

So the state behind a draw is only complete in those arrays and in what `SetRenderState_Simple` was
given: it is read at draw time, not as the entries are called.

## Pushbuffer written by the game

`D3DDevice_BeginPush_4` / `D3DDevice_EndPush` have 3 call sites: there the game writes NV2A methods
itself. Measured on the menu: 19 a frame, every one `SET_BEGIN_END(primitive)`, `INLINE_ARRAY(vertices)`,
`SET_BEGIN_END(0)`, an immediate-mode draw, which is how the engine draws everything 2D.

## The entries and what each must leave

The XDK's Direct3D 8 is replaced at its API, not decompiled (`tools/console/xbox/docs/libraries.md`): the
77 entries the game calls are answered by the port, and none of the XDK's 251 functions runs
(`py -3.14 tools/console/xbox/tools/lib_boundary.py --each xdk --whole bink d3d8` lists them: 77 by hand).
An entry can be answered when everything the game reads afterwards is written by the port, so each
contract was read from the XDK's recompiled body: what it pops, what it returns, what it leaves in the
game's memory. All are `stdcall` but the four marked fastcall (first two arguments in `ecx`, `edx`).
"Array" is `D3D__RenderState` or `D3D__TextureState`.

| Group | Entry (address) | Pops | Returns | Leaves in the game's memory |
|---|---|---:|---|---|
| device | `Direct3DCreate8` (`0x00157AC0`) | 1 | 1 | nothing |
| device | `Direct3D_CreateDevice` (`0x00155D10`) | 6 | `S_OK` | `*ppReturnedDeviceInterface` = `0x00163EF0`; the back buffer's and the depth buffer's surfaces (below), each with the device's reference; both arrays at Direct3D's defaults |
| device | `D3DDevice_Release` (`0x00155FE0`) | 0 | the references left | nothing |
| device | `D3DDevice_SetRenderTarget` (`0x00155DC0`) | 2 | - | the surfaces' internal references (their `Common`), and their texture's |
| device | `D3DDevice_GetRenderTarget2` (`0x001561C0`) | 0 | the surface drawn to | a reference on it |
| device | `D3DDevice_GetDepthStencilSurface2` (`0x001561E0`) | 0 | the depth surface, or 0 | a reference on it |
| device | `D3DDevice_SetGammaRamp` (`0x00155DE0`) | 2 | - | nothing (768 bytes kept by the port, for the screen) |
| device | `D3DDevice_GetGammaRamp` (`0x00155E70`) | 1 | - | `*pRamp`, 768 bytes: the last ramp set, the identity before any |
| device | `D3DDevice_Clear` (`0x001576D0`) | 6 | - | nothing |
| device | `D3DDevice_Swap` (`0x00157530`) | 1 | the frames swapped | nothing |
| state | `D3DDevice_SetRenderState_Simple` (`0x00157B00`), fastcall | 0 | - | nothing: the value is only sent |
| state | `D3DDevice_SetRenderState_<state>`, 30 entries, D3DRS 136 to 165 (`PSTextureModes`, `VertexBlend`, `FogColor`, `FillMode`, `BackFillMode`, `TwoSidedLighting`, `NormalizeNormals`, `ZEnable`, `StencilEnable`, `StencilFail`, `FrontFace`, `CullMode`, `TextureFactor`, `ZBias`, `LogicOp`, `EdgeAntiAlias`, `MultiSampleAntiAlias`, `MultiSampleMask`, `MultiSampleMode`, `MultiSampleRenderTargetMode`, `ShadowFunc`, `LineWidth`, `SampleAlpha`, `Dxt1NoiseEnable`, `YuvEnable`, `OcclusionCullEnable`, `StencilCullEnable`, `RopZCmpAlwaysRead`, `RopZRead`, `DoNotCullUncompressed`) | 1 | - | the array's entry, the value as given. `ZBias` also 77 to 81 (the two offset factors, -bias / 4 and -bias as floats, and the offset on for points, lines and fills while the bias is not zero) |
| state | `D3DDevice_SetTextureState_TexCoordIndex` (`0x00158360`), `_BorderColor` (`0x001584E0`), `_ColorKeyColor` (`0x00158520`) | 2 | - | the stage's array entry 28, 29, 30 |
| state | `D3DDevice_SetTextureState_BumpEnv` (`0x00158470`) | 3 | - | the stage's array entry `Type` |
| state | `D3DDevice_SetTransform` (`0x00155EA0`) | 2 | - | nothing |
| state | `D3DDevice_SetViewport` (`0x00156200`) | 1 | - | nothing |
| state | `D3DDevice_SetMaterial` (`0x00155FB0`) | 1 | - | nothing |
| state | `D3DDevice_SetLight` (`0x00156360`) | 2 | `S_OK` | nothing |
| state | `D3DDevice_LightEnable` (`0x00156540`) | 2 | `S_OK` | nothing |
| state | `D3DDevice_SetTexture` (`0x00156630`) | 2 | - | an internal reference on the texture, the one that was set let go (and destroyed if nothing else holds it) |
| shader | `D3DDevice_SetVertexShaderConstant1` (`0x001599F0`), `Constant4` (`0x00159A50`), fastcall | 0 | - | nothing |
| shader | `D3DDevice_SetVertexShaderConstantNotInline` (`0x00159BE0`), fastcall | 1 | - | nothing |
| shader | `D3DDevice_CreateVertexShader` (`0x001598B0`) | 4 | `S_OK` | `*pHandle`: an object with bit 0 set; its references at +0 and the program's instruction count at +8 |
| shader | `D3DDevice_GetVertexShaderSize` (`0x00159D90`) | 2 | - | `*pSize`: that count |
| shader | `D3DDevice_DeleteVertexShader` (`0x00159EF0`) | 1 | - | one reference less; the object freed with the last |
| shader | `D3DDevice_SetVertexShader` (`0x0015A010`), `LoadVertexShader` (`0x00159CB0`), `SelectVertexShader` (`0x00159D10`) | 1, 2, 2 | - | nothing |
| shader | `D3DDevice_SetVertexShaderInput` (`0x0015A170`) | 3 | - | an internal reference on each vertex buffer named, the previous call's let go |
| shader | `D3DDevice_CreatePixelShader` (`0x0015AD90`) | 2 | `S_OK` | `*pHandle`: 0xFC bytes, {1, 1, where the definition is, the definition's 0xF0 bytes} |
| shader | `D3DDevice_SetPixelShader` (`0x0015ADE0`) | 1 | - | nothing (a pure device: the arrays are left alone) |
| shader | `D3DDevice_SetPixelShaderConstant` (`0x0015AFE0`) | 3 | - | nothing |
| draw | `D3DDevice_SetStreamSource` (`0x00159C20`) | 3 | - | an internal reference on the vertex buffer, the stream's last one let go |
| draw | `D3DDevice_SetIndices` (`0x001567B0`) | 2 | - | an internal reference on the index data, the last one let go |
| draw | `D3DDevice_DrawVerticesUP` (`0x0015A3B0`), `DrawVertices` (`0x0015A510`), `DrawIndexedVertices` (`0x0015A5B0`) | 4, 3, 3 | - | nothing |
| draw | `D3DDevice_BeginPush_4` (`0x00155CC0`) | 1 | where the game writes its commands | room for `Count` DWORDs there |
| draw | `D3DDevice_EndPush` (`0x00155720`) | 1 | - | nothing |
| resource | `D3DDevice_CreateTexture2` (`0x0015A9C0`) | 7 | the texture, or 0 | a D3DTexture and its texels' memory (below) |
| resource | `D3DDevice_CreateVertexBuffer2` (`0x0015ACF0`) | 1 | the buffer, or 0 | a D3DVertexBuffer and its vertices' memory |
| resource | `D3DVertexBuffer_Lock2` (`0x0015AD40`) | 2 | `0x80000000 \| Data` | nothing |
| resource | `D3DTexture_LockRect` (`0x0015A990`) | 5 | - | `pLockedRect`: the level's pitch, and where its texels are |
| resource | `D3DTexture_GetSurfaceLevel2` (`0x0015A940`) | 2 | a surface of the level, or 0 | a D3DSurface, and a reference on the texture |
| resource | `D3DResource_Release` (`0x0015AC30`) | 1 | the references left | one reference less; the resource destroyed with the last, a surface's texture released first |

### The resources, as the XDK lays them out

`src/d3d_resources.c` makes them in the game's memory:

- **A texture**: 0x14 bytes, `Common`, `Data`, `Lock`, `Format`, `Size`. **A vertex buffer**: 0x0C
  bytes, `Common`, `Data`, `Lock`. **A surface**: 0x18 bytes, a texture's five fields and the texture it
  is a level of (0 for the device's own).
- `Common`: the game's references in the low 16 bits; the device's own in four bits at 0x00780000,
  0x00080000 for each place the resource is set in it (a stage's texture, a stream, the index data, a
  program's input, the render target, whose first hold also holds its texture); the kind at 0x00070000
  (0 a vertex buffer, 4 a texture, 5 a surface); 0x01000000 for "made by Direct3D". The resource lives
  while either count is not zero.
- `Data`: the physical address of the texels or the vertices, which the game reaches at `0x80000000 |
  Data`. The memory is the runtime's contiguous arena, where the kernel's `MmAllocateContiguousMemoryEx`
  took the XDK's (aligned to 0x80 for a texture).
- `Format`: 9, 4 for a cube, the dimensions at bit 4, the format code at bit 8, the levels at bit 16,
  log2 of the width, the height and the depth at bits 20, 24 and 28. `Size`, for a format whose sides
  are not kept as logarithms (the linear ones): the pitch over 64 less one at bit 24, the height less
  one at bit 12, the width less one. The pitch is the row's bytes rounded up to 64.
- A texture's levels follow one another with no padding: level n starts after levels 0 to n - 1, each
  `(1 << (w + h)) * bits / 8` bytes with w and h the logarithms of its sides, never less than 2 for
  DXT1, DXT3 and DXT5. A level's pitch is its width times the texel's bytes; twice its width for DXT1,
  four times for DXT3 and DXT5.
- The objects themselves come from the runtime's heap, not from XAPI's as the XDK's did (`LocalAlloc`),
  so their addresses and the game's own allocations around them are other than the console's. The
  device's two surfaces have no texels the game can reach (`Data` 0): no entry the game calls locks one.

### What the XDK did inside its entries, which the port does too

While the entries were wrapped, the bridge saw the calls the XDK made to its own entries. Answered by
hand, those are made on purpose:

- **Creating the device**: the vertex format XYZ; the back buffer and the depth buffer as the target
  (with it the viewport below); identity for the ten transforms; the render states 57 to 165 at their
  defaults (ZENABLE on when there is a depth buffer) and the 32 states of each stage (TEXCOORDINDEX the
  stage's number, the first stage's COLOROP MODULATE and ALPHAOP SELECTARG1); the depth and the stencil
  cleared.
- **`SetViewport`** (`0x00156200`) keeps the viewport cut to its target (640x480 for the back buffer,
  which is 1280 wide), and that one alone: it places what is drawn, and `SetScissors(0, 0, 0)`
  (`0x00156940`), which it ends in, makes it the GPU's window clip, so nothing is drawn outside it
  whatever the vertices. Its range of depths is clipped to only for the vertices the fixed pipeline
  transforms: for the ones already on the screen and for a program's, which `D3D_CommonSetViewport`
  (`0x001586A0`) tells apart by the vertex shader's flags 2 and 0x10, it is the whole range. A position
  already on the screen is not moved by it, nor its depth.
- **`SetRenderTarget`** sets the viewport to the whole target, {0, 0, 0x7FFFFFFF, 0x7FFFFFFF, 0, 1}, as
  the XDK passes it; it is the cut one `Swap`, `MultiSampleMode` (on the back buffer) and
  `MultiSampleRenderTargetMode` (on any other target) set again.
- **`Clear`** (`0x001576D0`) cuts each rectangle to that viewport and leaves out the ones with nothing
  left; with no rectangles it clears the viewport, not all of the target.
- **`SetGammaRamp`** is the video output's: the frame buffer stays as it was drawn. The game sets one
  ramp, for a gamma of 0.88 (`vcScreenSetGamma`, `vcScreenGamma`): 128 is shown as 116.
- **`Swap`**, with an antialiased back buffer, copies it to the screen with a draw of the XDK's own, for
  which it sets 19 render states and puts them back from `D3D__RenderState`. A pure device never reads
  a simple state back and the array keeps none the game sends: so after every `Swap` ALPHABLENDENABLE,
  ALPHATESTENABLE, DITHERENABLE and COLORWRITEENABLE (and SWATHWIDTH and one more) are the array's
  values again until the game sets them, on the console as here. It also sets the kept viewport and the
  first stage's texture again.
- **`LightEnable`** of a light never given gives it first as Direct3D's default, a white directional
  light down +z. **`SetVertexShader`** of a program loads it at 0 and selects it there.

## The bridge

`src/d3d11_bridge.c` answers the entries (`src/recomp_manual.c` defines each name and calls its answer).
It keeps what is the game's and the console's, the same on every platform, and draws through the port's
video interface:

| Entry | Notes |
|---|---|
| `Direct3D_CreateDevice` | the guest's presentation parameters read field by field into the interface's mode; the host's window is the backend's |
| `D3DDevice_Clear` | Xbox clear flags (target 0xF0, Z 0x01, stencil 0x02) translated; its rectangles cut to the viewport, as above, and cleared as a whole only when they are the whole target (a match of two players clears each half's depth) |
| `D3DDevice_Swap` | presents, held to 60 frames a second (`ROBOTECH_FPS`); `ROBOTECH_D3D11_DUMP=<prefix>` writes the back buffer to BMPs (one in `ROBOTECH_D3D11_DUMP_EVERY`, 30 by default, and the frames of `ROBOTECH_D3D11_DUMP_FRAMES=<frame>[-<frame>][,...]`) |
| `D3DDevice_SetTexture` | the guest texture (a D3DPixelContainer: Data, Format, Size) mirrored by a host texture of the same format and size, remade if the game reuses the address and given back when the game destroys it; no texture is a white 1x1, as on the console, and the stage's `COLOROP` is sent again, which the layer's `SetTexture` changes |
| `D3DTexture_LockRect` | marks the texture for upload before its next draw: the game writes the texels after the lock (Bink decodes every movie frame so) |
| `D3DDevice_SetVertexShader` | an FVF to the interface; a vertex program (handle with bit 0 set) loaded at 0 and run from there, as below |
| `D3DDevice_CreateVertexShader`, `LoadVertexShader`, `SelectVertexShader`, `SetVertexShaderInput`, `SetVertexShaderConstant1/4/NotInline` | vertex programs, run on the CPU with xboxrecomp's NV2A interpreter (`src/kernel/nv2a_vsh_interp.c`): the declaration says which stream, offset and type each `v` register reads; the program goes into program memory where `LoadVertexShader` puts it; the constants are the game's, plus `c-38`/`c-37` (the viewport scale and offset the XDK loads itself) set to 1 and 0 so the screen-space epilogue every XDK program ends in leaves x, y, z divided by w; the bridge maps them through the viewport and draws them as `XYZRHW` vertices with two colours and four coordinate sets. With `ROBOTECH_VP_GPU=1` they run on the GPU instead (`video_ProgramDraw`): the bridge gives the program from the slot a draw runs it from, its inputs, the constants and the guest's vertex bytes, and the backend makes a shader of it (`src/vertex_program_hlsl.c`, shader model 5, compiled the first time it is drawn; `ROBOTECH_VP_GPU_DUMP=<prefix>` writes each shader's HLSL) that ends as the CPU path does |
| `D3DDevice_DrawVerticesUP` | Xbox primitive types (TRIANGLELIST 5 ... QUADSTRIP 9, POLYGON 10) translated; a linear texture's coordinates, in texels on the Xbox, divided by its size |
| `D3DDevice_SetStreamSource` | the vertex buffer's Data is a physical address, like a texture's; an FVF draw reads stream 0, a vertex program the streams its declaration names |
| `D3DDevice_SetIndices` | the base vertex; the XDK's indexed draw takes its indices as a pointer |
| `D3DDevice_DrawVertices` | from stream 0 |
| `D3DDevice_DrawIndexedVertices` | 16-bit indices from the game's pointer |
| `D3DDevice_BeginPush_4`, `EndPush` | the game's own commands, written in memory of the port's and read at `EndPush`: each `SET_BEGIN_END` / `INLINE_ARRAY` / `SET_BEGIN_END(0)` a draw of the FVF in force (`ROBOTECH_D3D11_PUSH=1` counts the methods pushed) |
| `D3DDevice_SetTransform` | XDK numbering (VIEW 0, PROJECTION 1, TEXTURE0-3 2-5, WORLD 6-9); the texture matrices kept and given before each draw as D3D applies them: the identity where `TEXTURETRANSFORMFLAGS` is off, and for a set of one or two elements the row its 1 meets moved to the fourth (D3D completes (u, v) as (u, v, 1, 0), the layer's shader as (u, v, 0, 1)); a lit draw's normals times W^-T W, since the layer turns them by W^-1; the view's z turned and the projection's with it, since the layer's table fog takes -z for the depth (D3D's cameras look down +z), and the coordinates generated in camera space turned back by their texture matrix |
| `D3DDevice_SetViewport`, `SetMaterial`, `SetLight`, `LightEnable` | same structures on both sides, the viewport cut to the target |
| `D3DDevice_SetRenderTarget` | the surfaces are kept, and followed before each clear and draw. A level of a texture (the surface's +0x14) makes the texture a render target on the host, with a depth buffer of its size; a projective sampling of it (`PROJECTED`) samples a cube whose +Z face it is copied to, the coordinates made a direction (2s - q, q - 2t, q), since the layer divides by nothing |
| render states, texture-stage states | before each draw the bridge reads the game's own arrays (the inlined `SetRenderState` and the entries store every value there) and its copy of the simple states, and sends what changed, translated from the XDK's values (D3D8Types.h: `D3DCMP_*` 0x200.., `D3DBLEND_*` 0x300.., `D3DCULL_*` 0x900.. against `D3DRS_FRONTFACE`, write masks and wrap bits in other places, a different `D3DTOP_*` order) |
| `D3DDevice_SetPixelShader`, `CreatePixelShader`, `SetPixelShaderConstant` | kept and counted, not drawn with yet |
| `D3DDevice_SetGammaRamp` | kept, and given to the screen: the frames the bridge dumps are the ones before it, as xemu's |

The engine's movie player (`0x00118740` opens, `0x00118980` draws a frame, `0x00118940` closes; Bink
itself calls no D3D) draws a 640x448 `LIN_X8R8G8B8` (0x1E) texture it makes with `CreateTexture2` and
fills through `LockRect` every frame.

## The video interface

What answers an entry does not call the platform: it calls `src/video/video.h`, as Doom's game code
calls `i_video`, and a backend per platform implements it. The interface is the console's fixed
pipeline in the port's own terms: the screen (a mode, clear, present, the frame read back), textures
given in the console's formats and texels (the backend turns them into what its platform samples),
target textures, a cube and depth buffers to draw to, transforms, the viewport, a material, lights,
render states and stage states with the port's own values, draws of vertices laid out by an FVF, and
one draw of a vertex program from its instructions (the backend's shader writer makes its shader).

`src/video/video_d3d11.c` is the first backend: Direct3D 11 through xboxrecomp's D3D8 layer (`src/d3d`:
a Direct3D 8 device over Direct3D 11, which takes the console's formats), and Direct3D 11 directly for
what the layer has no call for (the clear of a part of the target, the cube a target is sampled through,
the frame read back, the vertex programs' shaders, buffers and draws). The window and its keys are there
too. The interface's values are numbered as the layer's, which the backend checks at compile time and
passes through; another backend translates them.

What the layer does otherwise than the console is put right there too. Its `Clear` leaves the rectangles
out. And it takes the vertices already on the screen to clip space by the back buffer's size, whatever is
drawn to, after which Direct3D 11 takes them to the viewport: in half of the screen they came out moved
and squashed. The viewport stays for them, since it is what cuts them, with the whole range of depths,
and their positions go as the ones that end where they were meant (`placed`; a program's on the GPU the
same, in its shader). Its gamma is right: it shows the ramp and puts the frame back.
`build/tests/test_video.exe` (`tests/video/test_video.c`) checks the three on every pixel, and
`tools/check_pads.py` looks at a match of two players.

Nothing of `src/d3d11_bridge.c` calls Direct3D 11 or the layer directly any more. What is still
Windows' beside the backend: `src/vertex_program_hlsl.c` writes HLSL (a GLSL writer is the next
backend's), and the bridge's file and function names still say `d3d11`.
