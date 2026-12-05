/**
 *    Name:        video.h
 *    Description: the port's video interface: what the Direct3D bridge draws through, whatever the platform
 *    Version:     0.2.0
 *    Created:     29-11-2026
 *    Modified:    30-11-2026
 *    Author:      Sebastian Toyos
 *
 *    The game's Direct3D 8 (the XDK's, replaced at its API) is answered by the bridge (d3d11_bridge.c),
 *    which keeps what is the game's and the console's: the XDK's values translated, the game's state
 *    arrays read, the guest's textures and vertices found, the vertex programs. What it draws, it draws
 *    through this interface, as Doom's game code draws through i_video; a backend per platform implements
 *    it (video_d3d11.c the first: Direct3D 11 through xboxrecomp's D3D8 layer). Nothing here names a
 *    platform's API, and no header of one is included.
 *
 *    The model is a fixed pipeline with four texture stages, the one the console's Direct3D 8 describes:
 *    transforms, a viewport, a material and lights, render states, per-stage states, vertices laid out by
 *    a flexible vertex format; and, beside it, vertex programs of the console's vertex unit, which a
 *    backend runs on its GPU from the program's own instructions (its shader writer: HLSL in the first
 *    backend, GLSL in the next).
 *
 *    The values are the port's own. They are numbered as Direct3D 8 numbers them on the PC, which the
 *    first backend's layer takes as they are; that backend checks each one at compile time, and another
 *    backend translates them.
 */
#ifndef VIDEO_H
#define VIDEO_H

#include <stddef.h>
#include <stdint.h>

#include "vertex_program_hlsl.h"    /* VertexProgramInput: one input of a vertex program */

#define VIDEO_STAGES            4
#define VIDEO_STREAMS           16

/* ── The screen ────────────────────────────────────────────── */

/* The screen the game asks for. The formats and the multisample type are the console's codes: a backend
 * makes of them what its platform has. */
typedef struct {
    uint32_t width, height;
    uint32_t color_format;
    uint32_t back_buffers;
    uint32_t multisample;
    uint32_t swap_effect;
    uint32_t depth;                 /* a depth buffer made with the screen */
    uint32_t depth_format;
    uint32_t flags;
    uint32_t refresh_hz;
    uint32_t interval;              /* frames a presentation waits */
} VideoMode;

/* A rectangle of a clear, in the target's pixels: left, top, and the right and the bottom just past it. */
typedef struct {
    int32_t x1, y1, x2, y2;
} VideoRect;

#define VIDEO_CLEAR_COLOR       0x01u
#define VIDEO_CLEAR_DEPTH       0x02u
#define VIDEO_CLEAR_STENCIL     0x04u

/* Makes the window and the device. Returns 0 when it cannot, and every other call then does nothing. */
int video_Open(const VideoMode *mode);
int video_Ready(void);
/* The back buffer's size. */
unsigned video_Width(void);
unsigned video_Height(void);

/* Clears `what` (VIDEO_CLEAR_*) in `count` rectangles of the target, which lie inside it, and leaves the
 * rest as it was; with a count of 0, in all of it. */
void video_Clear(uint32_t count, const VideoRect *rects, uint32_t what, uint32_t color, float z,
                 uint32_t stencil);
/* What the screen shows for each of the 256 values of red, then of green, then of blue, from the next
 * frame shown. It is the screen's: the frame itself, and video_Screenshot with it, stay as they are drawn. */
void video_SetGamma(const uint8_t ramp[768]);
/* Waits for the frame's time, 1 / fps of a second after the last one's; a fps of 0 or less does not wait. */
void video_Pace(double fps);
/* Shows the frame drawn, and attends the window: its messages, its keys. */
void video_Present(uint32_t flags);

/* The frame about to be presented, for the tools that check a run without looking at the window: rows
 * of R, G, B, A bytes from the top, `pitch` bytes apart, to free(). */
typedef struct {
    unsigned width, height, pitch;
    uint8_t *pixels;
} VideoImage;

int video_Screenshot(VideoImage *image);
/* One pixel of it, as the four bytes the back buffer keeps. */
int video_ReadPixel(unsigned x, unsigned y, uint32_t *value);

/* ── Textures and what is drawn to ─────────────────────────── */

typedef struct VideoTexture VideoTexture;
typedef struct VideoDepth VideoDepth;

/* A texture of the console's format `format` (its D3DFORMAT code): the texels are given as the console
 * keeps them, swizzled or in blocks, and the backend turns them into what its platform samples.
 * `target`: the game draws to it, and it is never written from memory. */
VideoTexture *video_TextureCreate(unsigned width, unsigned height, unsigned levels, uint32_t format, int target);
void video_TextureRelease(VideoTexture *texture);
/* A level's texels to write: `*pitch` bytes a row (a row of blocks for a format in blocks). NULL when
 * it cannot be written. */
void *video_TextureLock(VideoTexture *texture, unsigned level, int *pitch);
void video_TextureUnlock(VideoTexture *texture, unsigned level);
/* Whether a format keeps its texels in blocks of four by four. */
int video_FormatInBlocks(uint32_t format);

/* A cube the game can be shown a target texture through: six faces of `size`, cleared to nothing. */
VideoTexture *video_CubeCreate(unsigned size, uint32_t format);
/* What was drawn to `flat` to the cube's +Z face. */
void video_CubeCopyFace(VideoTexture *cube, const VideoTexture *flat);

VideoDepth *video_DepthCreate(unsigned width, unsigned height);
void video_DepthRelease(VideoDepth *depth);

/* Where the draws go: the first level of a target texture and a depth buffer, or the back buffer and its
 * own depth for NULL. Returns 0 when the texture cannot be drawn to, and the target is left as it was. */
int video_SetTarget(VideoTexture *color, VideoDepth *depth);

/* What a stage samples; NULL is no texture. */
void video_SetTexture(unsigned stage, VideoTexture *texture);

/* ── The fixed pipeline's state ────────────────────────────── */

typedef enum {
    VIDEO_VIEW = 2,
    VIDEO_PROJECTION = 3,
    VIDEO_TEXTURE0 = 16,            /* TEXTURE1 to 3 follow */
    VIDEO_WORLD = 256,              /* WORLD1 to 3 follow: the matrices a blended vertex is weighted by */
} VideoTransform;

typedef struct {
    uint32_t x, y, width, height;
    float min_z, max_z;
} VideoViewport;

typedef struct {
    float diffuse[4], ambient[4], specular[4], emissive[4];     /* r, g, b, a */
    float power;
} VideoMaterial;

typedef struct {
    uint32_t type;                  /* 1 a point, 2 a spot, 3 a direction */
    float diffuse[4], specular[4], ambient[4];
    float position[3], direction[3];
    float range, falloff;
    float attenuation[3];
    float theta, phi;
} VideoLight;

typedef enum {
    VIDEO_RS_ZENABLE = 7,
    VIDEO_RS_FILLMODE = 8,                  /* VIDEO_FILL_* */
    VIDEO_RS_SHADEMODE = 9,                 /* 1 flat, 2 Gouraud */
    VIDEO_RS_ZWRITEENABLE = 14,
    VIDEO_RS_ALPHATESTENABLE = 15,
    VIDEO_RS_SRCBLEND = 19,                 /* VIDEO_BLEND_* */
    VIDEO_RS_DESTBLEND = 20,
    VIDEO_RS_CULLMODE = 22,                 /* VIDEO_CULL_* */
    VIDEO_RS_ZFUNC = 23,                    /* VIDEO_CMP_* */
    VIDEO_RS_ALPHAREF = 24,
    VIDEO_RS_ALPHAFUNC = 25,
    VIDEO_RS_DITHERENABLE = 26,
    VIDEO_RS_ALPHABLENDENABLE = 27,
    VIDEO_RS_FOGENABLE = 28,
    VIDEO_RS_SPECULARENABLE = 29,
    VIDEO_RS_FOGCOLOR = 34,
    VIDEO_RS_FOGTABLEMODE = 35,
    VIDEO_RS_FOGSTART = 36,                 /* a float's bits, as FOGEND and FOGDENSITY */
    VIDEO_RS_FOGEND = 37,
    VIDEO_RS_FOGDENSITY = 38,
    VIDEO_RS_EDGEANTIALIAS = 40,
    VIDEO_RS_RANGEFOGENABLE = 48,
    VIDEO_RS_STENCILENABLE = 52,
    VIDEO_RS_STENCILFAIL = 53,              /* 1 keep, 2 zero, 3 replace, 4 and 5 saturating, 6 invert, 7 and 8 wrapping */
    VIDEO_RS_STENCILZFAIL = 54,
    VIDEO_RS_STENCILPASS = 55,
    VIDEO_RS_STENCILFUNC = 56,
    VIDEO_RS_STENCILREF = 57,
    VIDEO_RS_STENCILMASK = 58,
    VIDEO_RS_STENCILWRITEMASK = 59,
    VIDEO_RS_TEXTUREFACTOR = 60,
    VIDEO_RS_WRAP0 = 128,                   /* WRAP1 to 3 follow: bit 0 u, 1 v, 2 w */
    VIDEO_RS_WRAP1 = 129,
    VIDEO_RS_WRAP2 = 130,
    VIDEO_RS_WRAP3 = 131,
    VIDEO_RS_LIGHTING = 137,
    VIDEO_RS_AMBIENT = 139,
    VIDEO_RS_COLORVERTEX = 141,
    VIDEO_RS_LOCALVIEWER = 142,
    VIDEO_RS_NORMALIZENORMALS = 143,
    VIDEO_RS_DIFFUSEMATERIALSOURCE = 145,
    VIDEO_RS_SPECULARMATERIALSOURCE = 146,
    VIDEO_RS_AMBIENTMATERIALSOURCE = 147,
    VIDEO_RS_EMISSIVEMATERIALSOURCE = 148,
    VIDEO_RS_POINTSIZE = 154,
    VIDEO_RS_POINTSIZE_MIN = 155,
    VIDEO_RS_POINTSPRITEENABLE = 156,
    VIDEO_RS_POINTSCALEENABLE = 157,
    VIDEO_RS_COLORWRITEENABLE = 168,        /* bit 0 red, 1 green, 2 blue, 3 alpha */
    VIDEO_RS_BLENDOP = 171,                 /* 1 add, 2 subtract, 3 reversed, 4 minimum, 5 maximum */
} VideoRenderState;

enum { VIDEO_CMP_NEVER = 1, VIDEO_CMP_LESS, VIDEO_CMP_EQUAL, VIDEO_CMP_LESSEQUAL, VIDEO_CMP_GREATER,
       VIDEO_CMP_NOTEQUAL, VIDEO_CMP_GREATEREQUAL, VIDEO_CMP_ALWAYS };
enum { VIDEO_BLEND_ZERO = 1, VIDEO_BLEND_ONE, VIDEO_BLEND_SRCCOLOR, VIDEO_BLEND_INVSRCCOLOR,
       VIDEO_BLEND_SRCALPHA, VIDEO_BLEND_INVSRCALPHA, VIDEO_BLEND_DESTALPHA, VIDEO_BLEND_INVDESTALPHA,
       VIDEO_BLEND_DESTCOLOR, VIDEO_BLEND_INVDESTCOLOR, VIDEO_BLEND_SRCALPHASAT };
/* The winding culled; clockwise is the front for the cull modes. */
enum { VIDEO_CULL_NONE = 1, VIDEO_CULL_CW, VIDEO_CULL_CCW };
enum { VIDEO_FILL_POINT = 1, VIDEO_FILL_WIREFRAME, VIDEO_FILL_SOLID };

typedef enum {
    VIDEO_TSS_COLOROP = 1,                  /* VIDEO_TOP_* */
    VIDEO_TSS_COLORARG1 = 2,
    VIDEO_TSS_COLORARG2 = 3,
    VIDEO_TSS_ALPHAOP = 4,
    VIDEO_TSS_ALPHAARG1 = 5,
    VIDEO_TSS_ALPHAARG2 = 6,
    VIDEO_TSS_TEXCOORDINDEX = 11,           /* the coordinate set, or how it is generated in the high word */
    VIDEO_TSS_ADDRESSU = 13,                /* 1 wrap, 2 mirror, 3 clamp, 4 border */
    VIDEO_TSS_ADDRESSV = 14,
    VIDEO_TSS_MAGFILTER = 16,               /* 0 none, 1 point, 2 linear, 3 anisotropic */
    VIDEO_TSS_MINFILTER = 17,
    VIDEO_TSS_MIPFILTER = 18,
    VIDEO_TSS_MIPMAPLODBIAS = 19,
    VIDEO_TSS_MAXMIPLEVEL = 20,
    VIDEO_TSS_MAXANISOTROPY = 21,
    VIDEO_TSS_RESULTARG = 28,
} VideoStageState;

enum { VIDEO_TOP_DISABLE = 1, VIDEO_TOP_SELECTARG1, VIDEO_TOP_SELECTARG2, VIDEO_TOP_MODULATE,
       VIDEO_TOP_MODULATE2X, VIDEO_TOP_MODULATE4X, VIDEO_TOP_ADD, VIDEO_TOP_ADDSIGNED, VIDEO_TOP_ADDSIGNED2X,
       VIDEO_TOP_SUBTRACT, VIDEO_TOP_ADDSMOOTH, VIDEO_TOP_BLENDDIFFUSEALPHA, VIDEO_TOP_BLENDTEXTUREALPHA,
       VIDEO_TOP_BLENDFACTORALPHA, VIDEO_TOP_BLENDCURRENTALPHA, VIDEO_TOP_PREMODULATE,
       VIDEO_TOP_DOTPRODUCT3 = 24, VIDEO_TOP_MULTIPLYADD, VIDEO_TOP_LERP };
#define VIDEO_ADDRESS_CLAMP     3u
#define VIDEO_FILTER_LINEAR     2u
#define VIDEO_FILTER_ANISOTROPIC 3u

void video_SetTransform(VideoTransform which, const float matrix[16]);
/* The part of the target, inside it, that is drawn on: nothing is outside it, whatever the vertices. It
 * also places the vertices the pipeline or a vertex program transforms, their depth from min_z to max_z. */
void video_SetViewport(const VideoViewport *viewport);
void video_SetMaterial(const VideoMaterial *material);
void video_SetLight(uint32_t index, const VideoLight *light);
void video_LightEnable(uint32_t index, int on);
void video_SetRenderState(VideoRenderState state, uint32_t value);
void video_SetStageState(unsigned stage, VideoStageState state, uint32_t value);

/* ── Drawing ───────────────────────────────────────────────── */

/* The vertices' layout, as a flexible vertex format: the same bits on the console and the PC. */
#define VIDEO_FVF_POSITION_MASK 0x00Eu
#define VIDEO_FVF_XYZRHW        0x004u      /* already on the screen: x and y in the target's pixels, z the
                                               depth it has, whatever the viewport's range, and 1 / w */
#define VIDEO_FVF_NORMAL        0x010u
#define VIDEO_FVF_PSIZE         0x020u
#define VIDEO_FVF_DIFFUSE       0x040u
#define VIDEO_FVF_SPECULAR      0x080u
#define VIDEO_FVF_TEX4          0x400u

typedef enum {
    VIDEO_POINTS = 1,
    VIDEO_LINES,
    VIDEO_LINE_STRIP,
    VIDEO_TRIANGLES,
    VIDEO_TRIANGLE_STRIP,
    VIDEO_TRIANGLE_FAN,
    VIDEO_QUADS = 8,
} VideoPrimitive;

void video_SetVertexFormat(uint32_t fvf);
/* `count` primitives from the vertices given, `stride` bytes each. */
void video_Draw(VideoPrimitive primitive, unsigned count, const void *vertices, unsigned stride);
/* The same through 16-bit indices into the first `vertex_count` vertices. */
void video_DrawIndexed(VideoPrimitive primitive, unsigned vertex_count, unsigned count, const uint16_t *indices,
                       const void *vertices, unsigned stride);

/* ── Vertex programs on the GPU ────────────────────────────── */

/* One draw of a vertex program of the console's vertex unit, run by the backend's GPU: the backend makes
 * its shader from the instructions (and keeps it), reads the vertices from the game's own bytes, places
 * them by the viewport and ends as the fixed pipeline's pre-transformed vertices do (position on the
 * screen, two colours, four coordinate sets), into the pixel side the states above describe. */
typedef struct {
    const uint32_t (*program)[4];   /* program memory from the slot the draw runs it from */
    int slots;                      /* how many slots there are from there */
    const VertexProgramInput *inputs;
    int input_count;
    const void *declaration;        /* tells one selected declaration from another, for the backend's cache */
    int *changed;                   /* program memory, the start or the inputs changed since the last draw;
                                       cleared once the backend has the program's shader */
    uint32_t handle, start;         /* the game's handle and the start slot, for the log */
    const float (*constants)[4];    /* c[0..constant_count): the game's, in the vertex unit's numbering */
    int constant_count;
    int *constants_changed;         /* cleared once the backend has taken them */
    const uint8_t *stream[VIDEO_STREAMS];   /* each stream's vertex 0; NULL: not read */
    uint32_t stride[VIDEO_STREAMS];
    uint32_t stream_bytes[VIDEO_STREAMS];   /* what the draw reads of it, from its first vertex */
    VideoPrimitive primitive;
    unsigned count;                 /* primitives */
    uint32_t first, vertex_count;   /* the vertices read: [first, first + vertex_count) of the streams */
    uint32_t base;                  /* added to every vertex number */
    const uint16_t *indices;        /* from vertex 0; NULL: the vertices in order */
    uint32_t texture_set[VIDEO_STAGES];     /* the coordinate set each stage divides by its texture's size; 4: none */
    float texture_size[VIDEO_STAGES][2];
} VideoProgramDraw;

enum {
    VIDEO_PROGRAM_NOT_RUN,          /* the backend cannot run this program: the caller runs it on the CPU */
    VIDEO_PROGRAM_DRAWN,
    VIDEO_PROGRAM_FAILED,           /* nothing drawn, and the CPU could not have either */
};

int video_ProgramDraw(const VideoProgramDraw *draw);

#endif
