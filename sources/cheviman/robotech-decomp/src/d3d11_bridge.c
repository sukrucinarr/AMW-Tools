/**
 *    Name:        d3d11_bridge.c
 *    Description: the game's Direct3D 8 (the XDK's, statically linked into it) answered by the port
 *    Version:     0.6.0
 *    Created:     25-10-2026
 *    Modified:    01-12-2026
 *    Author:      Sebastian Toyos
 *
 *    The XDK's Direct3D 8 is replaced at the API the game calls, not decompiled: each of the 77 entries
 *    the game reaches (docs/d3d.md has the table) is answered here, and none of the XDK's code runs. An
 *    entry's answer has two sides. One is the game's and the console's, the same on every platform: the
 *    arguments read from the guest stack and popped as the entry's convention says, the XDK's values
 *    translated, the state arrays the game writes itself read before each draw, the guest's textures and
 *    vertices found, the vertex programs, and what Direct3D leaves in the game's memory (the resources,
 *    d3d_resources.c; the state arrays; what the calls return). The other is drawing, which goes through
 *    the port's video interface (video/video.h), whose first backend is Direct3D 11 (video/video_d3d11.c):
 *    nothing here names a platform.
 *
 *    recomp_manual.c defines each entry's name and calls its answer here, d3d11_<entry>. At that point
 *    esp points at the return address and the first stack argument is at esp + 4; the answer ends with
 *    ret(), which sets eax and pops the return address and the arguments.
 *
 *    ROBOTECH_D3D11=0 leaves the screen out: the entries still answer the game, and nothing is drawn.
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <xbox/xboxrecomp.h>
#include <nv2a_vsh_interp.h>

#include "d3d11_bridge.h"
#include "d3d_resources.h"
#include "sound_mixer.h"
#include "state_record.h"
#include "vertex_program_hlsl.h"
#include "video/video.h"

extern RECOMP_TLS uint32_t g_esp, g_eax, g_ecx, g_edx;
extern ptrdiff_t g_xbox_mem_offset;

/* The XDK's D3DCLEAR flags. Xbox splits the target into its four channels;
 * xboxrecomp's layer takes the PC values. */
#define XB_CLEAR_ZBUFFER   0x01u
#define XB_CLEAR_STENCIL   0x02u
#define XB_CLEAR_TARGET    0xF0u

/* An XDK texture is a D3DPixelContainer in guest memory: Common, Data (the
 * texels' physical address), Lock, Format, Size. Format packs the format
 * code, the mip levels and, for a swizzled texture, log2 of each side; a
 * linear one has its sides and pitch in Size instead. */
#define XB_RES_DATA        0x04u
#define XB_RES_FORMAT      0x0Cu
#define XB_RES_SIZE        0x10u
#define XB_CONTIG_BASE     0x80000000u
#define XB_CONTIG_SIZE     (64u * 1024u * 1024u)

#define BRIDGE_MAX_TEXTURES 256
#define BRIDGE_STAGES       4

/* The game's D3D keeps every render state and texture-stage state in arrays
 * of its own, indexed by the XDK's enums (D3D8Types.h): D3DDevice_SetRenderState
 * is inlined into the game and stores the value there as well as sending it,
 * and the texture-stage states are only stored, for D3D to send at the next
 * draw. The bridge reads them before each draw. */
#define XB_RENDER_STATE_VA  0x00166D58u     /* D3D__RenderState[D3DRS_MAX] */
#define XB_TEXTURE_STATE_VA 0x00166B58u     /* D3D__TextureState[4][D3DTSS_MAX] */
#define XB_RS_MAX           166
#define XB_TSS_MAX          32
#define XB_TSS_TEXTURETRANSFORMFLAGS 21
#define XB_TSS_TEXCOORDINDEX         28
#define XB_TTFF_PROJECTED            0x100u

/* The device the game is handed: the address of the XDK's own device object,
 * which the game keeps and only tests against zero. Nothing is kept there:
 * what the device holds is below, in the port. A D3DSurface is a
 * D3DPixelContainer and then the texture it is a level of, none for the
 * device's own. */
#define XB_DEVICE_VA             0x00163EF0u
#define XB_SURFACE_PARENT        0x14u
#define XB_FORMAT_A8R8G8B8       0x06u
#define XB_FORMAT_X8R8G8B8       0x07u
#define XB_CREATE_PUREDEVICE     0x10u      /* Direct3D_CreateDevice's BehaviorFlags */
#define XB_RS_SIMPLE_MAX         92         /* the states below are sent, not kept (the simple states) */
#define XB_RS_DEFERRED_MAX       136        /* from there on each state has an entry of its own */

typedef struct {
    uint32_t va;               /* the guest D3DTexture */
    uint32_t format_word, size_word;
    VideoTexture *host;
    unsigned width, height, levels, pitch;
    uint32_t format;
    int dirty;                 /* the game locked it since the last upload */
    int target;                /* the game draws to it: a render target on the host, never uploaded */
    VideoTexture *cube;  /* a target sampled projectively: copied to this cube's +Z face, sampled there */
} BridgeTexture;

/* What the XDK's device kept, which the entries need from one call to another. */
static uint32_t s_device_refs;         /* Direct3D_CreateDevice's reference; 0: no device */
static int s_pure_device;              /* made with D3DCREATE_PUREDEVICE: the simple states are never read back */
static uint32_t s_back_buffer, s_auto_depth;       /* the device's own surfaces (guest D3DSurfaces) */
static uint32_t s_render_target, s_depth_stencil;  /* the surfaces drawn to: SetRenderTarget's */
static uint32_t s_screen_width, s_screen_height;   /* the presentation's size, which a viewport on the back buffer is clamped to */
static VideoViewport s_device_viewport;            /* SetViewport's, clamped to the target as the XDK keeps it */
static uint32_t s_stage_va[4];         /* the textures set, each held while it is */
static uint32_t s_index_va;            /* SetIndices' index data, held too */
static uint32_t s_input_held[16], s_input_held_count;  /* SetVertexShaderInput's vertex buffers */
static uint32_t s_swaps;               /* what D3DDevice_Swap returns */
static uint8_t s_gamma[768];           /* the ramp: 256 of red, of green, of blue */
static uint8_t s_light_set[512];       /* the lights SetLight has given */
static uint32_t s_push_buffer, s_push_bytes;       /* the memory BeginPush hands the game to write in */
static unsigned s_presents, s_clears, s_draws;
static BridgeTexture s_tex[BRIDGE_MAX_TEXTURES];
static int s_tex_count;
static BridgeTexture *s_stage[BRIDGE_STAGES];
static uint32_t s_fvf;                 /* 0 while a vertex program is set */
static uint8_t *s_scratch;             /* vertices rewritten for the host */
static size_t s_scratch_size;
static uint32_t s_rs_sent[XB_RS_MAX], s_ts_sent[BRIDGE_STAGES][XB_TSS_MAX];
static int s_states_sent;              /* the arrays above hold what was sent */
static uint32_t s_tci[BRIDGE_STAGES] = { 0, 1, 2, 3 };
static uint32_t s_guest_rt = 0xFFFFFFFFu, s_guest_zs;  /* the surfaces the game draws to, as last seen */
static BridgeTexture *s_target;                /* the texture drawn to; NULL: the back buffer */
static VideoDepth *s_target_depth;      /* a depth buffer of its size */
static unsigned s_target_depth_w, s_target_depth_h;
static float s_world[16] = { 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 };  /* SetTransform's WORLD */
static float s_tex_matrix[BRIDGE_STAGES][16];  /* SetTransform's TEXTURE0-3, as the game set them */
static float s_tex_sent[BRIDGE_STAGES][16];    /* what the layer was given for them */
static int s_tex_matrix_set[BRIDGE_STAGES], s_tex_sent_valid[BRIDGE_STAGES];
static uint32_t s_stream_va, s_stream_stride, s_base_vertex;
static struct {
    uint32_t va, stride;
} s_streams[16];                       /* SetStreamSource's, every stream */
static struct Vprog *s_vprog;          /* the vertex program selected; NULL: the FVF */
static unsigned s_vp_draws, s_vp_failed;
static struct Vprog *vprog_find(uint32_t handle);
static void vprog_load(struct Vprog *p, uint32_t at);
static int vprog_transform(uint32_t first, uint32_t count, uint32_t base, uint32_t up_data, uint32_t up_stride);
static void vprog_draw(VideoPrimitive pt, unsigned count, unsigned vertices, const uint16_t *idx);
static const uint8_t *vprog_stream(uint32_t stream, uint32_t up_data, uint32_t up_stride, uint32_t *stride);
static unsigned vsdt_size(uint32_t type);
static int vprog_gpu_draw(VideoPrimitive pt, unsigned prims, uint32_t first, uint32_t count, uint32_t base,
                          const uint16_t *idx, uint32_t up_data, uint32_t up_stride);
static int vprog_gpu_on(void);
static unsigned s_vp_gpu_draws;        /* of those, on the GPU (ROBOTECH_VP_GPU) */
/* The program memory and the constants as the bridge gives them to the interpreter, kept for the GPU */
static uint32_t s_vsh_words[NV2A_VSH_SLOTS][4];
static uint32_t s_vsh_start;           /* the slot programs run from */
static int s_vsh_changed = 1;          /* either, or the program's inputs, since the last GPU draw */
static float s_vsh_constants[NV2A_VSH_CONSTANTS][4];
static int s_vsh_constants_changed = 1;
static unsigned s_skipped_vp;          /* draws left out: vertex program set */
static unsigned s_push_draws;          /* drawn from the game's own pushbuffer writes */
static uint32_t s_pixel_shader;        /* the game's, not routed yet */
static unsigned s_ps_draws;            /* draws made while one was set */
static unsigned s_xforms[10];          /* SetTransform calls, by XDK state */
static unsigned s_frame;               /* Swaps so far */
static uint32_t s_push_caller;         /* EndPush's return address, for the trace */

static uint32_t guest32(uint32_t va)
{
    return *(const volatile uint32_t *)((uintptr_t)va + g_xbox_mem_offset);
}

static const void *guest_ptr(uint32_t va)
{
    return va ? (const void *)((uintptr_t)va + g_xbox_mem_offset) : NULL;
}

/* The i-th stack argument of the function being wrapped, 0-based. */
static uint32_t arg(int i)
{
    return guest32(g_esp + 4u + 4u * (uint32_t)i);
}

unsigned d3d11_FrameCount(void)
{
    return s_frame;
}

int d3d11_BridgeOn(void)
{
    static int on = -1;

    if (on < 0) {
        const char *e = getenv("ROBOTECH_D3D11");
        on = !(e && *e == '0');
    }
    return on;
}

static void bridge_follow_target(void);
static void bridge_bind(uint32_t stage);

/* The size of what the game draws to: the screen's for the back buffer, which is wider than the screen
 * while it is antialiased; a texture's level's own. */
static void target_size(uint32_t *width, uint32_t *height)
{
    *width = s_screen_width;
    *height = s_screen_height;
    if (s_render_target && s_render_target != s_back_buffer)
        d3dres_Extent(guest32(s_render_target + XB_RES_FORMAT), guest32(s_render_target + XB_RES_SIZE),
                      width, height);
}

/* What D3DDevice_Clear(Count, pRects, Flags, Color, Z, Stencil) clears, the console's flags turned
 * into the interface's. As the XDK's does (0x001576D0), each rectangle is cut to the device's viewport
 * and left out when nothing of it remains, and with no rectangles the viewport is the one there is. */
static void bridge_clear(uint32_t count, uint32_t rects_va, uint32_t xflags, uint32_t color, uint32_t zbits,
                         uint32_t stencil)
{
    /* a rectangle is four 32-bit integers on both sides */
    const VideoRect *rects = (const VideoRect *)guest_ptr(rects_va);
    const int32_t left = (int32_t)s_device_viewport.x, top = (int32_t)s_device_viewport.y;
    const int32_t right = left + (int32_t)s_device_viewport.width;
    const int32_t bottom = top + (int32_t)s_device_viewport.height;
    VideoRect part = { left, top, right, bottom };
    uint32_t flags = 0, width, height, i = 0;
    float z;

    if (!video_Ready())
        return;
    bridge_follow_target();
    if (xflags & XB_CLEAR_TARGET)
        flags |= VIDEO_CLEAR_COLOR;
    if (xflags & XB_CLEAR_ZBUFFER)
        flags |= VIDEO_CLEAR_DEPTH;
    if (xflags & XB_CLEAR_STENCIL)
        flags |= VIDEO_CLEAR_STENCIL;
    memcpy(&z, &zbits, 4);
    target_size(&width, &height);
    do {
        if (count) {
            part = rects[i];
            part.x1 = part.x1 > left ? part.x1 : left;
            part.y1 = part.y1 > top ? part.y1 : top;
            part.x2 = part.x2 < right ? part.x2 : right;
            part.y2 = part.y2 < bottom ? part.y2 : bottom;
        }
        if (part.x1 >= part.x2 || part.y1 >= part.y2)
            continue;
        if (!part.x1 && !part.y1 && part.x2 == (int32_t)width && part.y2 == (int32_t)height)
            video_Clear(0, NULL, flags, color, z, stencil);
        else
            video_Clear(1, &part, flags, color, z, stencil);
    } while (++i < count);
    s_clears++;
}

/* ROBOTECH_D3D11_PICK=<frame>:<x>,<y>: in that frame, every draw that changes
 * the back buffer's pixel (x, y), 640 x 480, with what it was drawn with and
 * from where: which draw makes a pixel that differs from the original's. */
static void bridge_pick(const char *what)
{
    static long frame = -2;
    static unsigned px, py;
    static uint32_t last;
    static unsigned draws;
    uint32_t now = 0;

    if (frame == -2) {
        const char *e = getenv("ROBOTECH_D3D11_PICK");
        frame = e && sscanf(e, "%ld:%u,%u", &frame, &px, &py) == 3 ? frame : -1;
    }
    if (frame < 0 || s_frame != (unsigned)frame || s_target)
        return;
    draws++;
    if (!video_ReadPixel(px, py, &now))
        return;
    if (now != last) {
        const uint32_t *rs = s_rs_sent;
        fprintf(stderr, "[PICK] draw %u (%s) from 0x%08X: %08X -> %08X; texture 0x%08X, FVF 0x%X%s, "
                "LIGHTING %u, ALPHABLEND %u SRC %X DEST %X, CULL %X\n", draws, what, guest32(g_esp), last, now,
                s_stage[0] ? s_stage[0]->va : 0, s_fvf, s_vprog ? " (vertex program)" : "",
                rs[102], rs[59], rs[62], rs[63], rs[147]);
        last = now;
    }
}

/* The frame about to be presented as a BMP of 24 bits, to free(); NULL when it cannot be read back. */
static uint8_t *bridge_bmp(uint32_t *size)
{
    VideoImage image;
    uint8_t *bmp, *line;
    uint32_t row;
    unsigned x, y;

    if (!video_Screenshot(&image))
        return NULL;
    row = (image.width * 3 + 3) & ~3u;
    *size = 54 + row * image.height;
    bmp = (uint8_t *)calloc(1, *size);
    if (bmp) {
        bmp[0] = 'B'; bmp[1] = 'M';
        memcpy(bmp + 2, size, 4);
        bmp[10] = 54; bmp[14] = 40;
        memcpy(bmp + 18, &image.width, 4);
        memcpy(bmp + 22, &image.height, 4);
        bmp[26] = 1; bmp[28] = 24;
        /* R, G, B, A rows, written bottom-up as BGR. */
        for (line = bmp + 54, y = image.height; y-- > 0; line += row) {
            const uint8_t *p = image.pixels + (size_t)y * image.pitch;
            for (x = 0; x < image.width; x++) {
                line[x * 3 + 0] = p[x * 4 + 2];
                line[x * 3 + 1] = p[x * 4 + 1];
                line[x * 3 + 2] = p[x * 4 + 0];
            }
        }
    }
    free(image.pixels);
    return bmp;
}

/* Whether ROBOTECH_D3D11_DUMP_FRAMES names this frame. What is not a frame in it ends the game with
 * exit code 2. */
static int dump_asked(void)
{
    static const char *list = (const char *)-1;
    const char *at;

    if (list == (const char *)-1)
        list = getenv("ROBOTECH_D3D11_DUMP_FRAMES");
    for (at = list; at && *at; at += strcspn(at, ","), at += *at == ',') {
        unsigned first, last;
        int found = sscanf(at, "%u-%u", &first, &last);

        if (found < 1) {
            fprintf(stderr, "[D3D11] ROBOTECH_D3D11_DUMP_FRAMES: not a frame: %.60s\n", at);
            fflush(stderr);
            exit(2);
        }
        if (s_frame == first || (found == 2 && s_frame >= first && s_frame <= last))
            return 1;
    }
    return 0;
}

/* Write the back buffer about to be presented to <prefix>NNNNN.bmp: what the
 * bridge drew, checkable without looking at the window.
 * ROBOTECH_D3D11_DUMP=<prefix> turns it on, ROBOTECH_D3D11_DUMP_EVERY=<n>
 * keeps one present in n (30 by default), and
 * ROBOTECH_D3D11_DUMP_FRAMES=<frame>[-<frame>][,...] those frames too.
 * With ROBOTECH_RECORD_PICTURES the same bytes of every frame are hashed
 * (state_record.c). */
static void bridge_dump(void)
{
    static const char *prefix = (const char *)-1;
    static unsigned every;
    uint32_t size = 0;
    uint8_t *bmp;
    char path[512];
    int dumped;
    FILE *f;

    if (prefix == (const char *)-1) {
        const char *e = getenv("ROBOTECH_D3D11_DUMP_EVERY");
        prefix = getenv("ROBOTECH_D3D11_DUMP");
        every = e ? (unsigned)atoi(e) : 30;
        if (!every)
            every = 1;
    }
    dumped = prefix && (!(s_frame % every) || dump_asked());
    if (!dumped && !record_PicturesOn())
        return;
    bmp = bridge_bmp(&size);
    record_Picture(s_frame, bmp, size);
    if (dumped && bmp) {
        snprintf(path, sizeof path, "%s%05u.bmp", prefix, s_frame);
        f = fopen(path, "wb");
        if (f) {
            fwrite(bmp, 1, size, f);
            fclose(f);
        }
    }
    free(bmp);
}

/* ROBOTECH_WATCH=<address>[><offset>...][,...]: a 32-bit word of the game's memory, logged on the frames it
 * changes, for finding what a press or a screen sets and for what a scenario expects (tools/scenario.py).
 * All in hexadecimal: 1E6834 is the word at that address, and 1EA638>A4 the one 0xA4 past where the word
 * at 1EA638 points. While a pointer on the way is none of the game's memory the word is "none". One that
 * cannot be read, or more than there is room for, ends the game with exit code 2. */
#define WATCH_MAX       16
#define WATCH_STEPS     4
#define GAME_MEMORY     0x04000000u     /* the console's 64 MB, all of it mapped */

static struct {
    uint32_t at[WATCH_STEPS];           /* the address, and each offset after it */
    int steps;
    int there;                          /* whether its pointers were good the last time */
    uint32_t last;
} s_watch[WATCH_MAX];

/* The word a path comes to: 0 while one of its pointers is none. */
static int watch_read(int i, uint32_t *value)
{
    uint32_t va = s_watch[i].at[0];
    int k;

    for (k = 1; k < s_watch[i].steps; k++) {
        va = guest32(va);
        if (va < 0x10000u || va > GAME_MEMORY - 4u || s_watch[i].at[k] > GAME_MEMORY - 4u - va)
            return 0;
        va += s_watch[i].at[k];
    }
    *value = guest32(va);
    return 1;
}

static void watch_log(int i)
{
    char path[16 * WATCH_STEPS];
    int k, length = snprintf(path, sizeof path, "0x%08X", s_watch[i].at[0]);

    for (k = 1; k < s_watch[i].steps; k++)
        length += snprintf(path + length, sizeof path - length, ">%X", s_watch[i].at[k]);
    if (s_watch[i].there)
        fprintf(stderr, "[WATCH] frame %u %s = 0x%08X\n", s_frame, path, s_watch[i].last);
    else
        fprintf(stderr, "[WATCH] frame %u %s = none\n", s_frame, path);
}

/* One word of ROBOTECH_WATCH, an address and the offsets after it; 'text' goes on to what follows it. 0
 * when it is not one. */
static int watch_word(int i, const char **text)
{
    char *rest;

    for (s_watch[i].steps = 0; s_watch[i].steps < WATCH_STEPS; ++*text) {
        if (!strchr("0123456789ABCDEFabcdef", **text) || !**text)
            return 0;
        s_watch[i].at[s_watch[i].steps++] = strtoul(*text, &rest, 16);
        *text = rest;
        if (*rest != '>')
            return 1;
    }
    return 0;
}

/* Reads ROBOTECH_WATCH: how many words it has. */
static int watch_load(void)
{
    const char *e = getenv("ROBOTECH_WATCH"), *from;
    int count = 0;

    if (!e || !*e)
        return 0;
    for (;; e++) {
        from = e;
        if (count == WATCH_MAX || !watch_word(count, &e) || (*e && *e != ',')) {
            fprintf(stderr, "[WATCH] %s: %.60s\n",
                    count == WATCH_MAX ? "more words than there is room for" : "not a word to watch", from);
            fflush(stderr);
            exit(2);
        }
        count++;
        if (!*e)
            return count;
    }
}

static void bridge_watch(void)
{
    static int count = -1;
    int i, first = count < 0;

    if (first)
        count = watch_load();
    for (i = 0; i < count; i++) {
        uint32_t value = 0;
        int there = watch_read(i, &value);

        if (first || there != s_watch[i].there || (there && value != s_watch[i].last)) {
            s_watch[i].there = there;
            s_watch[i].last = value;
            watch_log(i);
        }
    }
}

/* Milliseconds, for the reports made every two seconds. */
static uint32_t ticks_ms(void)
{
    struct timespec t;

    timespec_get(&t, TIME_UTC);
    return (uint32_t)((uint64_t)t.tv_sec * 1000u + (uint64_t)t.tv_nsec / 1000000u);
}

/* The frame the game finished with D3DDevice_Swap(Flags), shown. The console's Swap waits for the
 * vertical blank; nothing makes the game wait here, so the frames are held to 60 a second
 * (ROBOTECH_FPS overrides; 0 does not hold them). */
static void bridge_present(uint32_t flags)
{
    static uint32_t last;
    static double fps = -1.0;
    uint32_t now;

    if (!video_Ready())
        return;
    bridge_dump();
    record_State(s_frame);
    if (fps < 0.0) {
        const char *e = getenv("ROBOTECH_FPS");
        fps = e ? atof(e) : 60.0;
        if (fps < 0.0)
            fps = 0.0;
    }
    video_Pace(fps);
    video_Present(flags);
    s_presents++;
    s_frame++;
    mixer_Presented();
    {
        /* ROBOTECH_EXIT_FRAME=<n>: leave once frame n is presented, so a run
         * compared with another ends on the same frame (tools/scenario.py) */
        static long exit_at = -2;
        if (exit_at == -2) {
            const char *e = getenv("ROBOTECH_EXIT_FRAME");
            exit_at = e ? atol(e) : -1;
        }
        if (exit_at > 0 && (long)s_frame >= exit_at) {
            fprintf(stderr, "[D3D11] frame %u presented: leaving (ROBOTECH_EXIT_FRAME)\n", s_frame);
            fflush(stderr);
            record_End(s_frame);
            exit(0);        /* what is kept at exit (the WAV, the sound's counts) is closed */
        }
    }
    bridge_watch();
    now = ticks_ms();
    if (!last)
        last = now;
    if (now - last >= 2000) {
        char gpu[32] = "";

        if (vprog_gpu_on())
            snprintf(gpu, sizeof gpu, "%u on the GPU, ", s_vp_gpu_draws);
        fprintf(stderr, "[D3D11] %.1f fps, %u clears, %u draws + %u pushed (%u with a pixel shader), "
                "%u by vertex program (%s%u could not run), %u left out, %d textures\n",
                s_presents * 1000.0 / (now - last), s_clears, s_draws, s_push_draws, s_ps_draws,
                s_vp_draws, gpu, s_vp_failed, s_skipped_vp, s_tex_count);
        if (getenv("ROBOTECH_D3D11_TRACE")) {
            fprintf(stderr, "[D3D11] transforms: view %u proj %u world %u world1-3 %u/%u/%u tex0 %u\n",
                    s_xforms[0], s_xforms[1], s_xforms[6], s_xforms[7], s_xforms[8], s_xforms[9], s_xforms[2]);
            memset(s_xforms, 0, sizeof s_xforms);
        }
        s_presents = s_clears = s_draws = s_push_draws = s_ps_draws = s_skipped_vp = 0;
        s_vp_draws = s_vp_failed = s_vp_gpu_draws = 0;
        last = now;
    }
}

/* ── Render and texture-stage states ───────────────────────── */

/* The XDK's values, as D3D8Types.h has them, to the layer's (PC) ones. */
static uint32_t xb_cmp(uint32_t v)
{
    return v >= 0x200 && v <= 0x207 ? VIDEO_CMP_NEVER + (v - 0x200) : VIDEO_CMP_ALWAYS;
}

static uint32_t xb_blend(uint32_t v)
{
    switch (v) {
    case 0:     return VIDEO_BLEND_ZERO;
    case 1:     return VIDEO_BLEND_ONE;
    case 0x300: return VIDEO_BLEND_SRCCOLOR;
    case 0x301: return VIDEO_BLEND_INVSRCCOLOR;
    case 0x302: return VIDEO_BLEND_SRCALPHA;
    case 0x303: return VIDEO_BLEND_INVSRCALPHA;
    case 0x304: return VIDEO_BLEND_DESTALPHA;
    case 0x305: return VIDEO_BLEND_INVDESTALPHA;
    case 0x306: return VIDEO_BLEND_DESTCOLOR;
    case 0x307: return VIDEO_BLEND_INVDESTCOLOR;
    case 0x308: return VIDEO_BLEND_SRCALPHASAT;
    }
    return VIDEO_BLEND_ONE;      /* the constant-colour factors have no D3D8 state */
}

static uint32_t xb_blendop(uint32_t v)
{
    switch (v) {
    case 0x800A: return 2;    /* SUBTRACT */
    case 0x800B: return 3;    /* REVSUBTRACT */
    case 0x8007: return 4;    /* MIN */
    case 0x8008: return 5;    /* MAX */
    }
    return 1;                 /* ADD, and the signed ones */
}

static uint32_t xb_stencilop(uint32_t v)
{
    switch (v) {
    case 0:      return 2;    /* ZERO */
    case 0x1E01: return 3;    /* REPLACE */
    case 0x1E02: return 4;    /* INCRSAT */
    case 0x1E03: return 5;    /* DECRSAT */
    case 0x150A: return 6;    /* INVERT */
    case 0x8507: return 7;    /* INCR */
    case 0x8508: return 8;    /* DECR */
    }
    return 1;                 /* KEEP */
}

static uint32_t xb_colorwrite(uint32_t v)
{
    return ((v & 0x00010000u) ? 1u : 0) | ((v & 0x00000100u) ? 2u : 0)
         | ((v & 0x00000001u) ? 4u : 0) | ((v & 0x01000000u) ? 8u : 0);
}

static uint32_t xb_wrap(uint32_t v)
{
    return ((v & 0x10u) ? 1u : 0) | ((v & 0x1000u) ? 2u : 0) | ((v & 0x100000u) ? 4u : 0);
}

static uint32_t xb_top(uint32_t v)
{
    switch (v) {
    case 13: return VIDEO_TOP_BLENDCURRENTALPHA;
    case 14: return VIDEO_TOP_BLENDTEXTUREALPHA;
    case 15: return VIDEO_TOP_BLENDFACTORALPHA;
    case 16: return VIDEO_TOP_BLENDTEXTUREALPHA;       /* ...PM: no layer op */
    case 17: return VIDEO_TOP_PREMODULATE;
    case 18: case 19: case 20: case 21:
        return VIDEO_TOP_MODULATE;                     /* MODULATE*_ADD*: no layer op */
    case 22: return VIDEO_TOP_DOTPRODUCT3;
    case 23: return VIDEO_TOP_MULTIPLYADD;
    case 24: return VIDEO_TOP_LERP;
    case 25: case 26:
        return VIDEO_TOP_SELECTARG1;                   /* BUMPENVMAP*: not modelled */
    }
    return v >= 1 && v <= 12 ? v : VIDEO_TOP_DISABLE;  /* DISABLE..BLENDDIFFUSEALPHA match */
}

enum { RS_RAW, RS_CMP, RS_BLEND, RS_BLENDOP, RS_STENCILOP, RS_FILL, RS_SHADE, RS_COLORWRITE, RS_WRAP };

static const struct { uint8_t xb; uint16_t pc; uint8_t kind; } s_rs_map[] = {
    { 57, VIDEO_RS_ZFUNC, RS_CMP },             { 58, VIDEO_RS_ALPHAFUNC, RS_CMP },
    { 59, VIDEO_RS_ALPHABLENDENABLE, RS_RAW },  { 60, VIDEO_RS_ALPHATESTENABLE, RS_RAW },
    { 61, VIDEO_RS_ALPHAREF, RS_RAW },          { 62, VIDEO_RS_SRCBLEND, RS_BLEND },
    { 63, VIDEO_RS_DESTBLEND, RS_BLEND },       { 64, VIDEO_RS_ZWRITEENABLE, RS_RAW },
    { 65, VIDEO_RS_DITHERENABLE, RS_RAW },      { 66, VIDEO_RS_SHADEMODE, RS_SHADE },
    { 67, VIDEO_RS_COLORWRITEENABLE, RS_COLORWRITE },
    { 68, VIDEO_RS_STENCILZFAIL, RS_STENCILOP }, { 69, VIDEO_RS_STENCILPASS, RS_STENCILOP },
    { 70, VIDEO_RS_STENCILFUNC, RS_CMP },       { 71, VIDEO_RS_STENCILREF, RS_RAW },
    { 72, VIDEO_RS_STENCILMASK, RS_RAW },       { 73, VIDEO_RS_STENCILWRITEMASK, RS_RAW },
    { 74, VIDEO_RS_BLENDOP, RS_BLENDOP },
    { 92, VIDEO_RS_FOGENABLE, RS_RAW },         { 93, VIDEO_RS_FOGTABLEMODE, RS_RAW },
    { 94, VIDEO_RS_FOGSTART, RS_RAW },          { 95, VIDEO_RS_FOGEND, RS_RAW },
    { 96, VIDEO_RS_FOGDENSITY, RS_RAW },        { 97, VIDEO_RS_RANGEFOGENABLE, RS_RAW },
    { 98, VIDEO_RS_WRAP0, RS_WRAP },            { 99, VIDEO_RS_WRAP1, RS_WRAP },
    { 100, VIDEO_RS_WRAP2, RS_WRAP },           { 101, VIDEO_RS_WRAP3, RS_WRAP },
    { 102, VIDEO_RS_LIGHTING, RS_RAW },         { 103, VIDEO_RS_SPECULARENABLE, RS_RAW },
    { 104, VIDEO_RS_LOCALVIEWER, RS_RAW },      { 105, VIDEO_RS_COLORVERTEX, RS_RAW },
    { 110, VIDEO_RS_SPECULARMATERIALSOURCE, RS_RAW }, { 111, VIDEO_RS_DIFFUSEMATERIALSOURCE, RS_RAW },
    { 112, VIDEO_RS_AMBIENTMATERIALSOURCE, RS_RAW },  { 113, VIDEO_RS_EMISSIVEMATERIALSOURCE, RS_RAW },
    { 115, VIDEO_RS_AMBIENT, RS_RAW },          { 116, VIDEO_RS_POINTSIZE, RS_RAW },
    { 117, VIDEO_RS_POINTSIZE_MIN, RS_RAW },    { 118, VIDEO_RS_POINTSPRITEENABLE, RS_RAW },
    { 119, VIDEO_RS_POINTSCALEENABLE, RS_RAW },
    { 138, VIDEO_RS_FOGCOLOR, RS_RAW },         { 139, VIDEO_RS_FILLMODE, RS_FILL },
    { 142, VIDEO_RS_NORMALIZENORMALS, RS_RAW }, { 143, VIDEO_RS_ZENABLE, RS_RAW },
    { 144, VIDEO_RS_STENCILENABLE, RS_RAW },    { 145, VIDEO_RS_STENCILFAIL, RS_STENCILOP },
    { 148, VIDEO_RS_TEXTUREFACTOR, RS_RAW },    { 151, VIDEO_RS_EDGEANTIALIAS, RS_RAW },
};

#define XB_RS_FRONTFACE 146
#define XB_RS_CULLMODE  147

static uint32_t rs_value(int kind, uint32_t v)
{
    switch (kind) {
    case RS_CMP:        return xb_cmp(v);
    case RS_BLEND:      return xb_blend(v);
    case RS_BLENDOP:    return xb_blendop(v);
    case RS_STENCILOP:  return xb_stencilop(v);
    case RS_FILL:       return v == 0x1B00 ? VIDEO_FILL_POINT : v == 0x1B01 ? VIDEO_FILL_WIREFRAME : VIDEO_FILL_SOLID;
    case RS_SHADE:      return v == 0x1D00 ? 1u : 2u;             /* FLAT, GOURAUD */
    case RS_COLORWRITE: return xb_colorwrite(v);
    case RS_WRAP:       return xb_wrap(v);
    }
    return v;
}

/* Xbox culls by winding against D3DRS_FRONTFACE; the layer culls by winding
 * alone, with clockwise as the front. A counter-clockwise front face swaps
 * which winding the cull mode names. */
static uint32_t xb_cull(uint32_t cull, uint32_t front)
{
    int cw;

    if (cull == 0)
        return VIDEO_CULL_NONE;
    cw = (cull == 0x900);
    if (front == 0x901)
        cw = !cw;
    return cw ? VIDEO_CULL_CW : VIDEO_CULL_CCW;
}

static const struct { uint8_t xb; uint16_t pc; uint8_t kind; } s_ts_map[] = {
    { 0, VIDEO_TSS_ADDRESSU, 1 },      { 1, VIDEO_TSS_ADDRESSV, 1 },
    { 3, VIDEO_TSS_MAGFILTER, 2 },     { 4, VIDEO_TSS_MINFILTER, 2 },     { 5, VIDEO_TSS_MIPFILTER, 2 },
    { 6, VIDEO_TSS_MIPMAPLODBIAS, 0 }, { 7, D3DTSS_MAXMIPLEVEL, 0 },   { 8, D3DTSS_MAXANISOTROPY, 0 },
    { 12, VIDEO_TSS_COLOROP, 3 },      { 14, VIDEO_TSS_COLORARG1, 0 },    { 15, VIDEO_TSS_COLORARG2, 0 },
    { 16, VIDEO_TSS_ALPHAOP, 3 },      { 18, VIDEO_TSS_ALPHAARG1, 0 },    { 19, VIDEO_TSS_ALPHAARG2, 0 },
    { 20, VIDEO_TSS_RESULTARG, 0 },
};

static uint32_t ts_value(int kind, uint32_t v)
{
    switch (kind) {
    case 1: return v == 5 ? VIDEO_ADDRESS_CLAMP : v;                 /* CLAMPTOEDGE */
    case 2: return v > VIDEO_FILTER_ANISOTROPIC ? VIDEO_FILTER_LINEAR : v;    /* QUINCUNX, GAUSSIANCUBIC */
    case 3: return xb_top(v);
    }
    return v;
}

/* The simple states (index < D3DRS_SIMPLE_MAX, 92) are the exception: the
 * game is built as a pure device, so the inlined SetRenderState sends them
 * through D3DDevice_SetRenderState_Simple and does not store them -- its
 * array kept D3D's defaults while the menu's text was drawn with blending.
 * SetRenderState_Simple takes the NV2A method the state is (the XDK's
 * D3DSIMPLERENDERSTATEENCODE, in D3D8.h) and the value as the XDK has it, so
 * the method says which state and the bridge keeps its own copy. */
static const uint16_t s_simple_method[XB_RS_SIMPLE_MAX] = {
    0x0260, 0x0264, 0x0268, 0x026C, 0x0270, 0x0274, 0x0278, 0x027C,    /*  0 PSALPHAINPUTS */
    0x0288, 0x028C, 0x0A60, 0x0A64, 0x0A68, 0x0A6C, 0x0A70, 0x0A74,    /*  8 */
    0x0A78, 0x0A7C, 0x0A80, 0x0A84, 0x0A88, 0x0A8C, 0x0A90, 0x0A94,    /* 16 */
    0x0A98, 0x0A9C, 0x0AA0, 0x0AA4, 0x0AA8, 0x0AAC, 0x0AB0, 0x0AB4,    /* 24 */
    0x0AB8, 0x0ABC, 0x0AC0, 0x0AC4, 0x0AC8, 0x0ACC, 0x0AD0, 0x0AD4,    /* 32 */
    0x0AD8, 0x0ADC, 0x17F8, 0x1E20, 0x1E24, 0x1E40, 0x1E44, 0x1E48,    /* 40 */
    0x1E4C, 0x1E50, 0x1E54, 0x1E58, 0x1E5C, 0x1E60, 0,      0x1E74,    /* 48; 54 reserved */
    0x1E78, 0x0354, 0x033C, 0x0304, 0x0300, 0x0340, 0x0344, 0x0348,    /* 56; 57 ZFUNC */
    0x035C, 0x0310, 0x037C, 0x0358, 0x0374, 0x0378, 0x0364, 0x0368,    /* 64 */
    0x036C, 0x0360, 0x0350, 0x034C, 0x09F8, 0x0384, 0x0388, 0x0330,    /* 72 */
    0x0334, 0x0338, 0x1D78, 0x147C, 0, 0, 0, 0,                        /* 80; 84.. unused */
    0, 0, 0, 0,
};
static uint32_t s_simple[XB_RS_SIMPLE_MAX];
static uint8_t s_simple_set[XB_RS_SIMPLE_MAX];

/* What D3DDevice_SetRenderState_Simple(Method, Value) sets: the state the method is. */
static void bridge_simple_state(uint32_t method, uint32_t value)
{
    int i;

    method &= 0x1FFCu;
    for (i = 0; i < XB_RS_SIMPLE_MAX; i++)
        if (s_simple_method[i] == method) {
            s_simple[i] = value;
            s_simple_set[i] = 1;
            return;
        }
}

/* The texture matrices as D3D applies them. A stage whose
 * TEXTURETRANSFORMFLAGS is DISABLE takes its coordinates as they are, and the
 * layer applies the matrix whatever the flag says. And D3D completes a
 * coordinate set of fewer than four elements with a 1 right after its own (a
 * 2D set is (u, v, 1, 0): a 2D texture scrolls by the matrix's third row),
 * where the layer's shader gets Direct3D 11's (u, v, 0, 1); so the row the 1
 * meets moves to the fourth, as Wine does. The menu's background emblem
 * scrolls a texture so; it stood still. */
static int bridge_make_cube(BridgeTexture *t);

static void bridge_texture_transforms(const uint32_t ts[BRIDGE_STAGES][XB_TSS_MAX])
{
    /* the elements of a coordinate set by the FVF's size field, D3DFVF_TEXTUREFORMATn */
    static const int elements[4] = { 2, 3, 4, 1 };
    int s, k;

    for (s = 0; s < BRIDGE_STAGES; s++) {
        float m[16];
        uint32_t set = s_tci[s] & 0xFFFFu;
        int n = 3;          /* a generated set (TCI_CAMERASPACE*, SPHEREMAP) is (x, y, z, 1) as in the layer */

        for (k = 0; k < 16; k++)
            m[k] = k % 5 == 0 ? 1.0f : 0.0f;
        if (ts[s][XB_TSS_TEXTURETRANSFORMFLAGS] && s_tex_matrix_set[s]) {
            uint32_t flags = ts[s][XB_TSS_TEXTURETRANSFORMFLAGS], count = flags & 0xFFu;

            memcpy(m, s_tex_matrix[s], sizeof m);
            if (!(s_tci[s] & 0xFFFF0000u))
                n = set < 8 ? elements[(s_fvf >> (16 + 2 * set)) & 3u] : 2;
            if (n < 3)
                memcpy(m + 12, m + 4 * n, 4 * sizeof m[0]);
            if ((flags & XB_TTFF_PROJECTED) && count >= 2 && count <= 4 && s_stage[s]
                    && bridge_make_cube(s_stage[s])) {
                /* (s, t, q) to (2s - q, q - 2t, q), q the last of the count: the
                 * direction that finds (s/q, t/q) on the cube's +Z face */
                float p[16];
                uint32_t q = count - 1;

                memcpy(p, m, sizeof p);
                for (k = 0; k < 4; k++) {
                    m[4 * k + 0] = 2.0f * p[4 * k + 0] - p[4 * k + q];
                    m[4 * k + 1] = p[4 * k + q] - 2.0f * p[4 * k + 1];
                    m[4 * k + 2] = p[4 * k + q];
                    m[4 * k + 3] = 0.0f;
                }
            }
        }
        if ((s_tci[s] & 0xFFFF0000u) >= 0x10000u && (s_tci[s] & 0xFFFF0000u) <= 0x30000u)
            for (k = 8; k < 12; k++)
                m[k] = -m[k];   /* the camera space's z, turned for the fog (d3d11_SetTransform), turned back */
        if (s_tex_sent_valid[s] && !memcmp(m, s_tex_sent[s], sizeof m))
            continue;
        video_SetTransform((VideoTransform)(VIDEO_TEXTURE0 + s), (const float *)m);
        memcpy(s_tex_sent[s], m, sizeof m);
        s_tex_sent_valid[s] = 1;
    }
}

/* Send what changed in the game's state arrays since the last draw. */
static void bridge_sync_states(void)
{
    uint32_t rs[XB_RS_MAX], ts[BRIDGE_STAGES][XB_TSS_MAX];
    size_t i;
    int s;

    memcpy(rs, guest_ptr(XB_RENDER_STATE_VA), sizeof rs);
    memcpy(ts, guest_ptr(XB_TEXTURE_STATE_VA), sizeof ts);
    for (s = 0; s < XB_RS_SIMPLE_MAX; s++)
        if (s_simple_set[s])
            rs[s] = s_simple[s];
    for (i = 0; i < sizeof s_rs_map / sizeof s_rs_map[0]; i++) {
        uint8_t x = s_rs_map[i].xb;
        if (s_states_sent && rs[x] == s_rs_sent[x])
            continue;
        video_SetRenderState((VideoRenderState)s_rs_map[i].pc,
                                      rs_value(s_rs_map[i].kind, rs[x]));
    }
    if (!s_states_sent || rs[XB_RS_CULLMODE] != s_rs_sent[XB_RS_CULLMODE]
            || rs[XB_RS_FRONTFACE] != s_rs_sent[XB_RS_FRONTFACE])
        video_SetRenderState(VIDEO_RS_CULLMODE,
                                      xb_cull(rs[XB_RS_CULLMODE], rs[XB_RS_FRONTFACE]));
    for (s = 0; s < BRIDGE_STAGES; s++) {
        for (i = 0; i < sizeof s_ts_map / sizeof s_ts_map[0]; i++) {
            uint8_t x = s_ts_map[i].xb;
            if (s_states_sent && ts[s][x] == s_ts_sent[s][x])
                continue;
            video_SetStageState((unsigned)s, (VideoStageState)s_ts_map[i].pc,
                                                ts_value(s_ts_map[i].kind, ts[s][x]));
        }
        /* the coordinate set a stage reads (low 16 bits), or how it is made
         * from the vertex (TCI_* in the high ones), the same on both sides */
        if (!s_states_sent || ts[s][XB_TSS_TEXCOORDINDEX] != s_tci[s]) {
            s_tci[s] = ts[s][XB_TSS_TEXCOORDINDEX];
            video_SetStageState((unsigned)s, VIDEO_TSS_TEXCOORDINDEX, s_tci[s]);
        }
    }
    bridge_texture_transforms(ts);
    memcpy(s_rs_sent, rs, sizeof rs);
    memcpy(s_ts_sent, ts, sizeof ts);
    s_states_sent = 1;
}

/* ── Transforms, viewport, material, lights ────────────────── */

/* ROBOTECH_D3D11_XFORM_FRAME=<n>: every transform and draw of frame n, the
 * matrices whole, for checking what the game's models are drawn with. */
static int xform_frame(void)
{
    static long want = -2;

    if (want == -2) {
        const char *e = getenv("ROBOTECH_D3D11_XFORM_FRAME");
        want = e ? atol(e) : -1;
    }
    return want >= 0 && s_frame == (unsigned)want;
}

/* A render state the game set as a float (the fog's start, end and density). */
static float rs_float(int state)
{
    float f;
    memcpy(&f, &s_rs_sent[state], sizeof f);
    return f;
}

/* D3DDevice_SetTransform(State, pMatrix): the XDK numbers the transforms
 * VIEW 0, PROJECTION 1, TEXTURE0-3 2-5, WORLD 6, WORLD1-3 7-9. */
static void bridge_set_transform(uint32_t state, const float *m)
{
    VideoTransform pc;

    if (!video_Ready() || !m || state > 9)
        return;
    s_xforms[state]++;
    if (xform_frame()) {
        const float *f = m;
        int k;

        fprintf(stderr, "[XFORM] state %u from 0x%08X:", state, guest32(g_esp));
        for (k = 0; k < 16; k++)
            fprintf(stderr, "%s%.3f", k % 4 ? " " : " | ", f[k]);
        fprintf(stderr, "\n");
    }
    if (state >= 2 && state <= 5) {
        /* the layer gets it before each draw, made to D3D's rules (bridge_texture_transforms) */
        memcpy(s_tex_matrix[state - 2], m, sizeof s_tex_matrix[0]);
        s_tex_matrix_set[state - 2] = 1;
        return;
    }
    if (state == 6)
        memcpy(s_world, m, sizeof s_world);
    if (state <= 1) {
        /* The layer's table fog takes -z of the camera-space position for the
         * depth, as if the camera looked down -z; D3D's cameras look down +z,
         * so no table fog ever showed (Ambush Hills' far hills, 2000 to 3400).
         * Its camera space gets z turned (the view's third column), the
         * projection takes it back (its third row), the position on screen is
         * the same; what else reads that space, the coordinates generated in
         * it, is turned back by their texture matrix (bridge_texture_transforms).
         * The lighting works in world space, and the eye's position does not
         * change. */
        float f[16];

        memcpy(f, m, sizeof f);
        if (state == 0) {
            f[2] = -f[2];
            f[6] = -f[6];
            f[10] = -f[10];
            f[14] = -f[14];
        } else {
            f[8] = -f[8];
            f[9] = -f[9];
            f[10] = -f[10];
            f[11] = -f[11];
        }
        video_SetTransform(state == 0 ? VIDEO_VIEW : VIDEO_PROJECTION, (const float *)f);
        return;
    }
    pc = (VideoTransform)(VIDEO_WORLD + (state - 6));
    video_SetTransform(pc, m);
}

/* What D3DDevice_SetViewport(pViewport) sets: the same six fields on both sides, cut to what it is on (the
 * screen's size for the back buffer, which is wider than the screen while it is antialiased; a texture's
 * level's own). The XDK keeps that one alone (0x00156200): it places what is drawn, it is the part of the
 * target that is drawn on, and the one Swap and the multisample states set again. */
static void bridge_set_viewport(const VideoViewport *vp)
{
    uint32_t width, height, right, bottom;

    target_size(&width, &height);
    right = vp->x + vp->width;
    bottom = vp->y + vp->height;
    if (right >= width)
        right = width;
    if (bottom >= height)
        bottom = height;
    s_device_viewport = *vp;
    s_device_viewport.width = right > vp->x ? right - vp->x : 0;
    s_device_viewport.height = bottom > vp->y ? bottom - vp->y : 0;
    if (video_Ready())
        video_SetViewport(&s_device_viewport);
}

/* D3DDevice_SetMaterial(pMaterial): 17 floats on both sides. */
static void do_SetMaterial(void)
{
    uint32_t m = arg(0);
    int k;

    if (!video_Ready() || !m)
        return;
    if (xform_frame()) {
        const float *f = (const float *)guest_ptr(m);
        fprintf(stderr, "[XFORM] material from 0x%08X: diffuse ambient specular emissive", guest32(g_esp));
        for (k = 0; k < 17; k++)
            fprintf(stderr, "%s%.3f", k % 4 ? " " : " | ", f[k]);
        fprintf(stderr, "\n");
    }
    video_SetMaterial((const VideoMaterial *)guest_ptr(m));
}

/* D3DDevice_SetLight(Index, pLight): the same layout and light types. */
static void bridge_set_light(uint32_t i, const VideoLight *l)
{
    int k;

    if (!video_Ready() || !l)
        return;
    if (xform_frame()) {
        const float *f = (const float *)l;
        fprintf(stderr, "[XFORM] light %u from 0x%08X: type %u, diffuse specular ambient position direction"
                " range falloff attenuation theta phi", i, guest32(g_esp), l->type);
        for (k = 1; k < 26; k++)
            fprintf(stderr, " %.3f", f[k]);
        fprintf(stderr, "\n");
    }
    video_SetLight(i, l);
}

/* D3DDevice_LightEnable(Index, bEnable). */
static void do_LightEnable(void)
{
    if (!video_Ready())
        return;
    if (xform_frame())
        fprintf(stderr, "[XFORM] light %u enabled %u from 0x%08X\n", arg(0), arg(1), guest32(g_esp));
    video_LightEnable(arg(0), (int)arg(1));
}

/* ── Textures ──────────────────────────────────────────────── */

/* Where a resource's data is, as the CPU sees it: Data is a physical address,
 * and physical memory shows through the contiguous window. */
static uint32_t phys_va(uint32_t data)
{
    return data < XB_CONTIG_SIZE ? XB_CONTIG_BASE + data : data;
}

/* The bridge's record of a guest texture, made (or remade, when the game
 * reuses the address for another texture) from its Format and Size words. */
static BridgeTexture *bridge_texture(uint32_t va)
{
    uint32_t fw = guest32(va + XB_RES_FORMAT), sw = guest32(va + XB_RES_SIZE);
    BridgeTexture *t = NULL;
    int i;

    for (i = 0; i < s_tex_count; i++)
        if (s_tex[i].va == va) {
            t = &s_tex[i];
            break;
        }
    if (t && t->format_word == fw && t->size_word == sw)
        return t;
    if (!t) {
        /* a record a destroyed texture left (bridge_forget), else a new one */
        for (i = 0; i < s_tex_count && !t; i++)
            if (!s_tex[i].va)
                t = &s_tex[i];
        if (!t) {
            if (s_tex_count == BRIDGE_MAX_TEXTURES)
                return NULL;
            t = &s_tex[s_tex_count++];
        }
    } else {
        video_TextureRelease(t->host);
        video_TextureRelease(t->cube);
    }
    memset(t, 0, sizeof *t);
    t->va = va;
    t->format_word = fw;
    t->size_word = sw;
    t->format = (fw >> 8) & 0xFFu;
    t->levels = (fw >> 16) & 0xFu;
    if (!t->levels)
        t->levels = 1;
    if (sw) {
        t->width = (sw & 0xFFFu) + 1;
        t->height = ((sw >> 12) & 0xFFFu) + 1;
        t->pitch = (((sw >> 24) & 0xFFu) + 1) * 64;
        t->levels = 1;
    } else {
        t->width = 1u << ((fw >> 20) & 0xFu);
        t->height = 1u << ((fw >> 24) & 0xFu);
    }
    t->host = video_TextureCreate(t->width, t->height, t->levels, t->format, 0);
    fprintf(stderr, "[D3D11] texture 0x%08X: %ux%u format 0x%02X, %u level(s)%s: %s\n",
            va, t->width, t->height, (unsigned)t->format, t->levels, sw ? ", linear" : "",
            t->host ? "created" : "failed");
    t->dirty = 1;
    return t;
}

/* A texture the game destroyed (d3d_resources.c tells): its record is free
 * for another, and what the host kept for it is given back. */
static void bridge_forget(uint32_t va)
{
    uint32_t s;
    int i;

    for (i = 0; i < s_tex_count; i++) {
        BridgeTexture *t = &s_tex[i];

        if (t->va != va)
            continue;
        for (s = 0; s < BRIDGE_STAGES; s++)
            if (s_stage[s] == t)
                s_stage[s] = NULL;
        if (s_target == t)
            s_target = NULL;
        video_TextureRelease(t->host);
        video_TextureRelease(t->cube);
        memset(t, 0, sizeof *t);
    }
}

/* Copy the guest's texels into the host texture, level by level. The backend
 * takes the bytes as the Xbox keeps them (swizzled formats are unswizzled on
 * upload); only a linear texture's rows need repacking, its guest pitch
 * being a multiple of 64. A block-compressed level has a row per four lines
 * of texels: copying a row per line wrote four times past the layer's
 * buffer, and the heap corruption ended the process with no report. */
static void bridge_upload(BridgeTexture *t)
{
    const uint8_t *src = (const uint8_t *)guest_ptr(phys_va(guest32(t->va + XB_RES_DATA)));
    int blocks = video_FormatInBlocks(t->format);
    unsigned level;

    if (!t->host || !src || t->target)
        return;
    for (level = 0; level < t->levels; level++) {
        unsigned h = t->height >> level ? t->height >> level : 1;
        unsigned rows = blocks ? (h + 3) / 4 : h;
        unsigned row_bytes, y;
        int pitch = 0;
        uint8_t *bits = (uint8_t *)video_TextureLock(t->host, level, &pitch);

        if (!bits)
            break;
        if (t->pitch) {
            row_bytes = (unsigned)pitch < t->pitch ? (unsigned)pitch : t->pitch;
            for (y = 0; y < rows; y++)
                memcpy(bits + (size_t)y * pitch, src + (size_t)y * t->pitch, row_bytes);
        } else {
            /* Swizzled levels follow one another with no padding. */
            size_t bytes = (size_t)pitch * rows;
            memcpy(bits, src, bytes);
            src += bytes;
        }
        video_TextureUnlock(t->host, level);
    }
    t->dirty = 0;
}

/* Gives the layer what a stage samples: the host texture of the guest one
 * set there, or its cube when it has one. Again after either is remade.
 * The layer's SetTexture changes the stage's COLOROP as D3D does not: no
 * texture turns it to DISABLE, a texture on a DISABLE stage to MODULATE. So
 * the stage gets the game's COLOROP again, the one last sent: the training's
 * shadow is drawn with no texture and SELECTARG2 of TFACTOR, black, and the
 * layer drew it with the stage off, in the vertices' white. And a stage
 * with no texture samples opaque white, as on the console (D3D's no texture),
 * where the layer's would sample nothing: the letterbox of the scenes, black
 * quads with MODULATE of TEXTURE and DIFFUSE and no texture, went
 * transparent. */
static void bridge_bind(uint32_t stage)
{
    static VideoTexture *white;
    BridgeTexture *t = s_stage[stage];
    VideoTexture *host = NULL;

    if (!white && (white = video_TextureCreate(1, 1, 1, XB_FORMAT_A8R8G8B8, 0)) != NULL) {
        int pitch = 0;
        uint32_t *bits = (uint32_t *)video_TextureLock(white, 0, &pitch);

        if (bits) {
            *bits = 0xFFFFFFFFu;
            video_TextureUnlock(white, 0);
        }
    }
    if (t)
        host = t->cube ? t->cube : t->host;
    video_SetTexture(stage, host ? host : white);
    if (s_states_sent)
        video_SetStageState(stage, VIDEO_TSS_COLOROP, xb_top(s_ts_sent[stage][12]));
}

/* What D3DDevice_SetTexture(Stage, pTexture) makes the stage sample. */
static void bridge_set_texture(uint32_t stage, uint32_t va)
{
    BridgeTexture *t;

    if (!video_Ready() || stage >= BRIDGE_STAGES)
        return;
    t = va ? bridge_texture(va) : NULL;
    s_stage[stage] = t;
    bridge_bind(stage);
}

/* D3DTexture_LockRect: the game is about to write the texels (Bink decodes
 * every movie frame this way), so the texture is uploaded again before its
 * next draw. */
static void bridge_texture_written(uint32_t va)
{
    int i;

    if (!video_Ready())
        return;
    for (i = 0; i < s_tex_count; i++)
        if (s_tex[i].va == va)
            s_tex[i].dirty = 1;
}

/* ── Render targets ────────────────────────────────────────── */

/* The stages that sample t, given its host texture again after it was remade. */
static void bridge_rebind(const BridgeTexture *t)
{
    uint32_t s;

    for (s = 0; s < BRIDGE_STAGES; s++)
        if (s_stage[s] == t)
            bridge_bind(s);
}

/* A texture the game draws to becomes a render target on the host, its
 * first level only; what the game samples from it after is what was drawn
 * there, never the guest's bytes. */
static int bridge_make_target(BridgeTexture *t)
{
    if (t->target)
        return t->host != NULL;
    video_TextureRelease(t->host);
    t->host = NULL;
    t->target = 1;
    t->levels = 1;
    t->dirty = 0;
    t->host = video_TextureCreate(t->width, t->height, 1, t->format, 1);
    fprintf(stderr, "[D3D11] texture 0x%08X: %ux%u format 0x%02X, a render target: %s\n",
            t->va, t->width, t->height, (unsigned)t->format, t->host ? "created" : "failed");
    bridge_rebind(t);
    return t->host != NULL;
}

/* A depth buffer the size of a texture drawn to. The game draws to one with
 * none (the training's shadow, the fighter seen from the light), and the layer would take the back
 * buffer's, of another size; so the texture gets its own, cleared each time
 * it is set, which nothing drawn in one pass can tell from none. */
static VideoDepth *bridge_target_depth(unsigned w, unsigned h)
{
    if (s_target_depth && (s_target_depth_w != w || s_target_depth_h != h)) {
        video_DepthRelease(s_target_depth);
        s_target_depth = NULL;
    }
    if (!s_target_depth)
        s_target_depth = video_DepthCreate(w, h);
    s_target_depth_w = w;
    s_target_depth_h = h;
    return s_target_depth;
}

/* A texture the game draws to and then samples projectively: its
 * TEXTURETRANSFORMFLAGS have PROJECTED, the coordinates divided by their last
 * before sampling (the training's shadow, cast by its own texture matrix
 * from a camera-space position). The layer's shader samples a 2D texture
 * with the coordinates as they come, divided by nothing; a cube texture,
 * though, is sampled by a direction, the same whatever its length. So the
 * texture goes to the +Z face of a cube of its size, and a stage
 * sampling it gets the coordinates (2s - q, q - 2t, q) (bridge_texture_transforms):
 * on that face, at (s/q, t/q). Where s/q or t/q is outside 0..1 the
 * direction leaves the face for one of the other five, all cleared to
 * nothing as the border the game keeps around what it draws (a viewport a
 * texel inside the texture) would have given.
 *
 * The game still draws to the 2D texture: drawn to the face itself, nothing
 * arrived there (the layer binds a depth buffer of its own, a plain 2D one,
 * with every target). What was drawn goes to the face by a copy, on the
 * GPU, each time the game leaves the texture (bridge_follow_target), and
 * once as the cube is made. */
static void bridge_copy_to_cube(const BridgeTexture *t)
{
    video_CubeCopyFace(t->cube, t->host);
}

static int bridge_make_cube(BridgeTexture *t)
{
    if (t->cube)
        return 1;
    if (!t->target || !t->host || t->width != t->height)
        return 0;
    t->cube = video_CubeCreate(t->width, t->format);
    fprintf(stderr, "[D3D11] texture 0x%08X: sampled projectively, copied to a cube of %u: %s\n",
            t->va, t->width, t->cube ? "created" : "failed");
    if (!t->cube)
        return 0;
    bridge_copy_to_cube(t);
    bridge_rebind(t);
    return 1;
}

/* The game sets where it draws with D3DDevice_SetRenderTarget, which keeps
 * the surfaces (s_render_target, s_depth_stencil); before each clear and draw
 * the bridge looks there, and draws where the game does: a level of a
 * texture, or the back buffer. With the back buffer only, the training's
 * shadow pass cleared the scene drawn so far to black and drew the fighter
 * white over it. */
static void bridge_follow_target(void)
{
    static int shown;
    uint32_t rt = s_render_target, zs = s_depth_stencil, parent;
    BridgeTexture *t = NULL;
    int drawn_to = 0;

    if (!s_device_refs)
        return;
    if (rt == s_guest_rt && zs == s_guest_zs)
        return;
    s_guest_rt = rt;
    s_guest_zs = zs;
    if (s_target && s_target->cube)
        bridge_copy_to_cube(s_target);    /* what the pass drew, for the projective sampling */
    parent = rt ? guest32(rt + XB_SURFACE_PARENT) : 0;
    if (parent)
        t = bridge_texture(parent);
    if (t && bridge_make_target(t)) {
        VideoDepth *depth = bridge_target_depth(t->width, t->height);

        if (video_SetTarget(t->host, depth)) {
            if (depth)
                video_Clear(0, NULL, VIDEO_CLEAR_DEPTH, 0, 1.0f, 0);
            s_target = t;
            drawn_to = 1;
        }
    }
    if (!drawn_to) {
        video_SetTarget(NULL, NULL);        /* the back buffer and its depth */
        s_target = NULL;
    }
    if (shown < 4) {
        shown++;
        fprintf(stderr, "[D3D11] drawing to surface 0x%08X (depth 0x%08X): %s 0x%08X\n", rt, zs,
                s_target ? "a level of texture" : parent ? "not routed, back buffer for texture" :
                "the back buffer", parent);
    }
}

/* ── Drawing ───────────────────────────────────────────────── */

/* D3DDevice_SetVertexShader(Handle). An FVF code goes through as it is; a
 * vertex program (its handle has bit 0 set) is not routed yet. */
static void bridge_set_vertex_shader(uint32_t handle)
{
    if (!video_Ready())
        return;
    if (handle & 1u) {
        /* a program: loaded at 0 and run from there (vertex programs below) */
        s_vprog = vprog_find(handle);
        vprog_load(s_vprog, 0);
        nv2a_vsh_set_start_slot(0);
        s_vsh_start = 0;
        s_vsh_changed = 1;
        s_fvf = 0;
        return;
    }
    s_vprog = NULL;
    s_fvf = handle;
    video_SetVertexFormat(handle);
}

/* Where an FVF vertex's texture coordinates start, and how many floats each
 * set has. The FVF bits are the same on the Xbox and the PC. */
static unsigned fvf_texcoords(uint32_t fvf, unsigned floats[8])
{
    static const unsigned pos_bytes[8] = { 0, 12, 16, 16, 20, 24, 28, 0 };
    unsigned off = pos_bytes[(fvf >> 1) & 7u], sets = (fvf >> 8) & 0xFu, k;

    if (fvf & VIDEO_FVF_NORMAL)   off += 12;
    if (fvf & 0x020u)          off += 4;      /* D3DFVF_PSIZE */
    if (fvf & VIDEO_FVF_DIFFUSE)  off += 4;
    if (fvf & VIDEO_FVF_SPECULAR) off += 4;
    for (k = 0; k < 8; k++) {
        static const unsigned size_floats[4] = { 2, 3, 4, 1 };
        floats[k] = k < sets ? size_floats[(fvf >> (16 + 2 * k)) & 3u] : 0;
    }
    return off;
}

/* A linear texture is sampled with coordinates in texels on the Xbox, and in
 * 0..1 on the host: the game's vertices go to the host with those sets
 * divided by the texture's size. Stage k reads the set its TEXCOORDINDEX
 * names (k by default). Returns the vertices to draw, the game's own when
 * nothing needs rewriting. */
/* The layer lights with the normals times the inverse of the world matrix,
 * where D3D takes the inverse's transpose (it uploads the transpose of the
 * transpose, for a shader that reads matrices by columns): on a rotated
 * object the normal turns the other way, and the training's fences were lit
 * on the side away from the light. So a lit draw's normals go to it times
 * W^-T W (the world's 3 x 3, vectors in rows), which its W^-1 turns into the
 * normals D3D lights with. Returns 0 when that is the identity. */
static int normal_fix(float a[9])
{
    const float *w = s_world;
    const float m[9] = { w[0], w[1], w[2], w[4], w[5], w[6], w[8], w[9], w[10] };
    float inv[9], det;
    int i, j, k, same = 1;

    det = m[0] * (m[4] * m[8] - m[5] * m[7]) - m[1] * (m[3] * m[8] - m[5] * m[6])
        + m[2] * (m[3] * m[7] - m[4] * m[6]);
    if (det == 0.0f)
        return 0;
    inv[0] = (m[4] * m[8] - m[5] * m[7]) / det;
    inv[1] = (m[2] * m[7] - m[1] * m[8]) / det;
    inv[2] = (m[1] * m[5] - m[2] * m[4]) / det;
    inv[3] = (m[5] * m[6] - m[3] * m[8]) / det;
    inv[4] = (m[0] * m[8] - m[2] * m[6]) / det;
    inv[5] = (m[2] * m[3] - m[0] * m[5]) / det;
    inv[6] = (m[3] * m[7] - m[4] * m[6]) / det;
    inv[7] = (m[1] * m[6] - m[0] * m[7]) / det;
    inv[8] = (m[0] * m[4] - m[1] * m[3]) / det;
    for (i = 0; i < 3; i++)
        for (j = 0; j < 3; j++) {
            float s = 0.0f;
            for (k = 0; k < 3; k++)
                s += inv[k * 3 + i] * m[k * 3 + j];
            a[i * 3 + j] = s;
            if (fabsf(s - (i == j ? 1.0f : 0.0f)) > 1e-5f)
                same = 0;
        }
    return !same;
}

static const void *bridge_vertices(const uint8_t *src, unsigned vertices, unsigned stride)
{
    static const unsigned pos_bytes[8] = { 0, 12, 16, 16, 20, 24, 28, 0 };
    unsigned floats[8], off, k, v;
    size_t bytes = (size_t)vertices * stride;
    float fix[9];
    int any = 0, normals;

    if (!s_fvf)
        return src;
    off = fvf_texcoords(s_fvf, floats);
    for (k = 0; k < BRIDGE_STAGES; k++)
        if (s_tci[k] < 8 && floats[s_tci[k]] && s_stage[k] && s_stage[k]->pitch)
            any = 1;
    normals = s_rs_sent[102] && (s_fvf & VIDEO_FVF_NORMAL) && (s_fvf & VIDEO_FVF_POSITION_MASK) != VIDEO_FVF_XYZRHW
              && normal_fix(fix);
    if (!any && !normals)
        return src;
    if (bytes > s_scratch_size) {
        free(s_scratch);
        s_scratch = (uint8_t *)malloc(bytes);
        s_scratch_size = s_scratch ? bytes : 0;
        if (!s_scratch)
            return src;
    }
    memcpy(s_scratch, src, bytes);
    for (k = 0; k < BRIDGE_STAGES; k++) {
        BridgeTexture *t = s_stage[k];
        unsigned set = s_tci[k], set_off = off, j;

        if (set >= 8 || !floats[set] || !t || !t->pitch)
            continue;
        for (j = 0; j < set; j++)
            set_off += floats[j] * 4;
        for (v = 0; v < vertices; v++) {
            float *uv = (float *)(s_scratch + (size_t)v * stride + set_off);
            uv[0] /= (float)t->width;
            if (floats[set] > 1)
                uv[1] /= (float)t->height;
        }
    }
    if (normals)
        for (v = 0; v < vertices; v++) {
            float *n = (float *)(s_scratch + (size_t)v * stride + pos_bytes[(s_fvf >> 1) & 7u]);
            float x = n[0], y = n[1], z = n[2];

            n[0] = x * fix[0] + y * fix[3] + z * fix[6];
            n[1] = x * fix[1] + y * fix[4] + z * fix[7];
            n[2] = x * fix[2] + y * fix[5] + z * fix[8];
        }
    return s_scratch;
}

/* The XDK's primitive types, and the layer's (PC) ones they become. A line
 * loop draws as a strip, a quad strip as a triangle strip and a polygon as a
 * fan, which is what they are made of. */
static int bridge_primitive(uint32_t xb, uint32_t vertices, VideoPrimitive *pt, unsigned *count)
{
    switch (xb) {
    case 1: *pt = VIDEO_POINTS;     *count = vertices;                       return 1;
    case 2: *pt = VIDEO_LINES;      *count = vertices / 2;                   return 1;
    case 3:
    case 4: *pt = VIDEO_LINE_STRIP;     *count = vertices > 1 ? vertices - 1 : 0; return 1;
    case 5: *pt = VIDEO_TRIANGLES;  *count = vertices / 3;                   return 1;
    case 6:
    case 9: *pt = VIDEO_TRIANGLE_STRIP; *count = vertices > 2 ? vertices - 2 : 0; return 1;
    case 7:
    case 10: *pt = VIDEO_TRIANGLE_FAN;  *count = vertices > 2 ? vertices - 2 : 0; return 1;
    case 8: *pt = VIDEO_QUADS;      *count = vertices / 4;                   return 1;
    }
    return 0;
}

/* What every draw needs first: the states the game set since the last one,
 * and the textures it wrote. Returns 0 when the draw cannot be routed yet: a
 * vertex program is set, and the bridge has no translation for those. */
static int bridge_before_draw(void)
{
    int s;

    if (!s_fvf && !s_vprog) {
        s_skipped_vp++;
        return 0;
    }
    if (s_pixel_shader)
        s_ps_draws++;
    bridge_follow_target();
    bridge_sync_states();
    for (s = 0; s < BRIDGE_STAGES; s++)
        if (s_stage[s] && s_stage[s]->dirty)
            bridge_upload(s_stage[s]);
    return 1;
}

/* D3DDevice_DrawVerticesUP(PrimitiveType, VertexCount, pVertexStreamZeroData,
 * VertexStreamZeroStride). */
static void do_DrawVerticesUP(void)
{
    uint32_t xbtype = arg(0), vertices = arg(1), data = arg(2), stride = arg(3);
    VideoPrimitive pt;
    unsigned count;

    if (!video_Ready() || !data || !bridge_primitive(xbtype, vertices, &pt, &count) || !count)
        return;
    if (!bridge_before_draw())
        return;
    if (s_vprog) {
        if (vprog_gpu_draw(pt, count, 0, vertices, 0, NULL, data, stride))
            return;
        if (vprog_transform(0, vertices, 0, data, stride))
            vprog_draw(pt, count, vertices, NULL);
        else
            s_vp_failed++;
        return;
    }
    video_Draw(pt, count,
                                   bridge_vertices((const uint8_t *)guest_ptr(data), vertices, stride),
                                   stride);
    bridge_pick("vertices UP");
    s_draws++;
}

/* D3DDevice_SetPixelShader(Handle): not routed yet, only noted, so the
 * bridge's log says how many draws are made with one. */
static void do_SetPixelShader(void)
{
    s_pixel_shader = arg(0);
}

/* ── Vertex programs ───────────────────────────────────────── */

/* The game's models are drawn with vertex programs, not the fixed pipeline:
 * measured on the menu's Valkyrie, a program per pass (the cel-shaded body
 * and its outline) reads position, normal and texture coordinates, and takes
 * each part's world-view-projection matrix in c0-c3 (SetVertexShaderConstant4
 * between parts: no SetTransform at all). The layer's own translator lays
 * the inputs out in a fixed order and writes oPos as clip space, while this
 * game's declarations put the normal in v1 and its programs end, as every
 * XDK program does, in the screen-space epilogue (oPos * c-38, times 1/w,
 * plus c-37). So the bridge runs the programs itself, on the CPU, with
 * xboxrecomp's NV2A interpreter -- the one that draws the Valkyrie right
 * through the pushbuffer executor -- and hands the layer the vertices
 * transformed: XYZRHW, the two colours, four texture coordinate sets.
 *
 * c-38 and c-37 (c[58], c[59]) are the viewport scale and offset, which the
 * XDK's own code loads, never the game: they are set here to 1 and 0, so the
 * epilogue leaves x, y, z divided by w, and the viewport maps them. Vertices
 * behind the eye are not clipped (pre-transformed vertices never are); the
 * menu has none. ROBOTECH_D3D11_VSH_DUMP=<prefix> writes each program as
 * created, <prefix><handle>.bin. */

#define VPROG_MAX       32
#define VPROG_ATTRS     16
/* Two floats a texture coordinate set: the layer reads the FVF's size field
 * as the count of floats (0 being 2), not as the XDK and the PC encode it, so
 * two is the one size both read alike. Cube-map and projective coordinates
 * (z, w) are not carried yet. */
#define VPROG_FVF       (VIDEO_FVF_XYZRHW | VIDEO_FVF_DIFFUSE | VIDEO_FVF_SPECULAR | VIDEO_FVF_TEX4)

typedef VertexProgramInput VprogAttr;  /* reg, type, stream, offset */

typedef struct Vprog {
    uint32_t handle;
    VprogAttr attr[VPROG_ATTRS];
    int nattr;
    uint32_t words[NV2A_VSH_SLOTS * 4];
    int insns;
} Vprog;

typedef struct {
    float x, y, z, rhw;
    uint32_t diffuse, specular;
    float t[4][2];
} VprogVertex;

static Vprog s_vprogs[VPROG_MAX];
static int s_nvprogs;
static uint32_t s_vsh_args[3];
static struct {
    uint32_t vb, stride, offset;
} s_vsi[16];                            /* SetVertexShaderInput's streams */
static uint32_t s_vsi_count;
static VprogVertex *s_vout;
static unsigned s_vout_cap;

static struct Vprog *vprog_find(uint32_t handle)
{
    int i;

    if (!handle)
        return NULL;            /* no program's: a deleted one's record keeps 0 until it is taken again */
    for (i = 0; i < s_nvprogs; i++)
        if (s_vprogs[i].handle == handle)
            return &s_vprogs[i];
    return NULL;
}

/* The bytes an attribute of a D3DVSDT_* type takes in its stream. */
static unsigned vsdt_size(uint32_t type)
{
    unsigned n = (type >> 4) & 0xFu;

    switch (type & 0xFu) {
    case 0x2: return type == 0x72 ? 12 : (type == 0x02 ? 0 : 4 * n);   /* FLOATn, FLOAT2H, NONE */
    case 0x0: return 4;                                                 /* D3DCOLOR */
    case 0x5:                                                           /* SHORTn */
    case 0x1: return 2 * n;                                             /* NORMSHORTn */
    case 0x6: return 4;                                                 /* NORMPACKED3 */
    case 0x4: return n;                                                 /* PBYTEn */
    }
    return 0;
}

/* D3DDevice_CreateVertexShader(pDeclaration, pFunction, pHandle, Usage):
 * the declaration becomes a list of (register, type, stream, offset) and
 * the program's instructions are kept for LoadVertexShader. pFunction is the
 * XDK's compiled form: a header, instructions << 16 | 0x2078, then four
 * DWORDs an instruction. */
static void do_CreateVertexShaderArgs(void)
{
    s_vsh_args[0] = arg(0);
    s_vsh_args[1] = arg(1);
    s_vsh_args[2] = arg(2);
}

static void do_CreateVertexShaderDone(void)
{
    uint32_t handle = s_vsh_args[2] ? guest32(s_vsh_args[2]) : 0, decl = s_vsh_args[0];
    uint32_t func = s_vsh_args[1], header, stream = 0, offset = 0, i;
    const char *dump = getenv("ROBOTECH_D3D11_VSH_DUMP");
    Vprog *p;

    if (!video_Ready() || !handle || !func)
        return;
    p = vprog_find(handle);
    if (!p) {
        /* a record a deleted program left, else a new one */
        for (i = 0; i < (uint32_t)s_nvprogs && !p; i++)
            if (!s_vprogs[i].handle && &s_vprogs[i] != s_vprog)
                p = &s_vprogs[i];
        if (!p) {
            if (s_nvprogs == VPROG_MAX)
                return;
            p = &s_vprogs[s_nvprogs++];
        }
    }
    memset(p, 0, sizeof *p);
    p->handle = handle;
    header = guest32(func);
    p->insns = (int)(header >> 16);
    if (p->insns > NV2A_VSH_SLOTS)
        p->insns = NV2A_VSH_SLOTS;
    for (i = 0; i < (uint32_t)p->insns * 4; i++)
        p->words[i] = guest32(func + 4 + 4 * i);
    for (i = 0; decl && i < 64; i++) {
        uint32_t t = guest32(decl + 4 * i);

        if (t == 0xFFFFFFFFu)
            break;
        switch (t >> 29) {
        case 1:                                         /* STREAM(n) */
            stream = t & 0xFu;
            offset = 0;
            break;
        case 2:                                         /* REG(reg, type), SKIP, SKIPBYTES */
            if (t & 0x10000000u)
                offset += ((t >> 16) & 0xFu) * ((t & 0x08000000u) ? 1u : 4u);
            else if (p->nattr < VPROG_ATTRS) {
                VprogAttr *a = &p->attr[p->nattr++];

                a->reg = (uint8_t)(t & 0x1Fu);
                a->type = (uint8_t)((t >> 16) & 0xFFu);
                a->stream = (uint8_t)stream;
                a->offset = (uint8_t)offset;
                offset += vsdt_size(a->type);
            }
            break;
        case 4:                                         /* CONST(address, count): its data follows */
            i += ((t >> 25) & 0xFu) * 4;
            break;
        case 5:                                         /* extension: its data follows */
            i += (t >> 24) & 0x1Fu;
            break;
        }
    }
    fprintf(stderr, "[D3D11] vertex program 0x%08X: %d instructions, %d inputs\n",
            handle, p->insns, p->nattr);
    s_vsh_changed = 1;
    if (dump) {
        char path[512];
        FILE *f;

        snprintf(path, sizeof path, "%s%08X.bin", dump, handle);
        f = fopen(path, "wb");
        if (f) {
            fwrite(guest_ptr(func), 4, 1 + (size_t)p->insns * 4, f);
            fclose(f);
        }
    }
}

static void vprog_load(struct Vprog *p, uint32_t at)
{
    int i;

    for (i = 0; p && i < p->insns && at + (uint32_t)i < NV2A_VSH_SLOTS; i++) {
        nv2a_vsh_set_instruction(at + (uint32_t)i, &p->words[4 * i]);
        memcpy(s_vsh_words[at + (uint32_t)i], &p->words[4 * i], sizeof s_vsh_words[0]);
    }
    s_vsh_changed = 1;
}

/* D3DDevice_LoadVertexShader(Handle, Address): the program into program
 * memory at Address. */
static void do_LoadVertexShader(void)
{
    vprog_load(vprog_find(arg(0)), arg(1));
}

/* D3DDevice_SelectVertexShader(Handle, Address): run from Address, reading
 * the inputs Handle's declaration names (a null Handle keeps the current). */
static void do_SelectVertexShader(void)
{
    if (!video_Ready())
        return;
    if (arg(0))
        s_vprog = vprog_find(arg(0));
    nv2a_vsh_set_start_slot(arg(1));
    s_vsh_start = arg(1);
    s_vsh_changed = 1;
}

/* D3DDevice_SetVertexShaderInput(Handle, StreamCount, pStreamInputs): the
 * streams a program reads, instead of SetStreamSource's, until it is called
 * with none. Each D3DSTREAM_INPUT is VertexBuffer, Stride, Offset. */
static void do_SetVertexShaderInput(void)
{
    uint32_t count = arg(1), in = arg(2), i;

    s_vsi_count = in && count <= 16 ? count : 0;
    for (i = 0; i < s_vsi_count; i++) {
        s_vsi[i].vb = guest32(in + 12 * i);
        s_vsi[i].stride = guest32(in + 12 * i + 4);
        s_vsi[i].offset = guest32(in + 12 * i + 8);
    }
    if (arg(0) & 1u) {
        s_vprog = vprog_find(arg(0));
        s_vsh_changed = 1;
    }
}

/* D3DDevice_SetVertexShaderConstant1/4/NotInline, fastcall: ecx the
 * register already biased by 96 (c[0..191]), edx the data. */
static void do_SetVertexShaderConstant(int count)
{
    uint32_t reg = g_ecx, data = g_edx, n = count ? (uint32_t)count : arg(0) / 4, i;

    for (i = 0; i < n && reg + i < NV2A_VSH_CONSTANTS; i++) {
        nv2a_vsh_set_constant(reg + i, (const float *)guest_ptr(data + 16 * i));
        memcpy(s_vsh_constants[reg + i], guest_ptr(data + 16 * i), sizeof s_vsh_constants[0]);
        s_vsh_constants_changed = 1;
    }
    if (xform_frame()) {
        fprintf(stderr, "[XFORM] constants c%u..c%u:", reg, reg + n - 1);
        for (i = 0; i < n * 4 && i < 16; i++)
            fprintf(stderr, " %.3f", ((const float *)guest_ptr(data))[i]);
        fprintf(stderr, "%s\n", n > 4 ? " ..." : "");
    }
}

/* Where vertex 0 of a program's stream is, and its stride: SetVertexShaderInput's
 * streams when set, else SetStreamSource's; for DrawVerticesUP stream 0 is the
 * game's own pointer. */
static const uint8_t *vprog_stream(uint32_t stream, uint32_t up_data, uint32_t up_stride, uint32_t *stride)
{
    uint32_t vb, extra = 0;

    if (up_data && stream == 0) {
        *stride = up_stride;
        return (const uint8_t *)guest_ptr(up_data);
    }
    if (s_vsi_count) {
        if (stream >= s_vsi_count)
            return NULL;
        vb = s_vsi[stream].vb;
        *stride = s_vsi[stream].stride;
        extra = s_vsi[stream].offset;
    } else {
        vb = s_streams[stream].va;
        *stride = s_streams[stream].stride;
    }
    if (!vb)
        return NULL;
    return (const uint8_t *)guest_ptr(phys_va(guest32(vb + XB_RES_DATA)) + extra);
}

/* One attribute, as the vertex unit expands it into four floats. */
static void vprog_fetch(uint32_t type, const uint8_t *src, float v[4])
{
    unsigned n = (type >> 4) & 0xFu, k;

    v[0] = v[1] = v[2] = 0.0f;
    v[3] = 1.0f;
    switch (type & 0xFu) {
    case 0x2:
        if (type == 0x72) {                     /* FLOAT2H: x, y, w */
            memcpy(&v[0], src, 8);
            memcpy(&v[3], src + 8, 4);
        } else if (type != 0x02)
            memcpy(v, src, 4 * (n > 4 ? 4 : n));
        break;
    case 0x0: {                                 /* D3DCOLOR: ARGB to r, g, b, a */
        uint32_t c;

        memcpy(&c, src, 4);
        v[0] = ((c >> 16) & 0xFFu) / 255.0f;
        v[1] = ((c >> 8) & 0xFFu) / 255.0f;
        v[2] = (c & 0xFFu) / 255.0f;
        v[3] = (c >> 24) / 255.0f;
        break;
    }
    case 0x5:                                   /* SHORTn */
    case 0x1:                                   /* NORMSHORTn */
        for (k = 0; k < n && k < 4; k++) {
            int16_t x;

            memcpy(&x, src + 2 * k, 2);
            v[k] = (type & 0xFu) == 0x1 ? x / 32767.0f : (float)x;
        }
        break;
    case 0x6: {                                 /* NORMPACKED3: 11, 11, 10 bits */
        uint32_t c;

        memcpy(&c, src, 4);
        v[0] = (float)((int32_t)(c << 21) >> 21) / 1023.0f;
        v[1] = (float)((int32_t)(c << 10) >> 21) / 1023.0f;
        v[2] = (float)((int32_t)c >> 22) / 511.0f;
        break;
    }
    case 0x4:                                   /* PBYTEn */
        for (k = 0; k < n && k < 4; k++)
            v[k] = src[k] / 255.0f;
        break;
    }
}

static uint32_t vprog_color(const float c[4])
{
    uint32_t out = 0;
    int k;

    for (k = 0; k < 4; k++) {
        float x = c[k] < 0.0f ? 0.0f : c[k] > 1.0f ? 1.0f : c[k];
        static const int shift[4] = { 16, 8, 0, 24 };

        out |= (uint32_t)(x * 255.0f + 0.5f) << shift[k];
    }
    return out;
}

/* Runs the selected program on vertices [first, first + count) of its
 * streams, offset by base, into s_vout[first..]. Returns 0 when it cannot
 * (no program, no stream data, nothing to run), and the draw is left out. */
static int vprog_transform(uint32_t first, uint32_t count, uint32_t base, uint32_t up_data, uint32_t up_stride)
{
    static const float scale[4] = { 1.0f, 1.0f, 1.0f, 1.0f }, zero[4] = { 0 };
    const uint8_t *src[16] = { 0 };
    uint32_t stride[16] = { 0 }, v;
    float in[NV2A_VSH_INPUTS][4];
    const VideoViewport *view = &s_device_viewport;
    Nv2aVshOutput out;
    int a;

    if (!s_vprog)
        return 0;
    if (first + count > s_vout_cap) {
        unsigned cap = first + count + 1024;
        VprogVertex *grown = (VprogVertex *)realloc(s_vout, cap * sizeof *grown);

        if (!grown)
            return 0;
        s_vout = grown;
        s_vout_cap = cap;
    }
    for (a = 0; a < s_vprog->nattr; a++) {
        uint32_t st = s_vprog->attr[a].stream;

        if (!src[st] && !(src[st] = vprog_stream(st, up_data, up_stride, &stride[st])))
            return 0;
    }
    nv2a_vsh_set_constant(58, scale);           /* c-38: the viewport scale */
    nv2a_vsh_set_constant(59, zero);            /* c-37: its offset */
    for (v = first; v < first + count; v++) {
        VprogVertex *o = &s_vout[v];
        float w;
        int k;

        for (k = 0; k < NV2A_VSH_INPUTS; k++) {
            in[k][0] = in[k][1] = in[k][2] = 0.0f;
            in[k][3] = 1.0f;
        }
        for (a = 0; a < s_vprog->nattr; a++) {
            const VprogAttr *at = &s_vprog->attr[a];

            if (at->reg < NV2A_VSH_INPUTS)
                vprog_fetch(at->type, src[at->stream] + (size_t)(v + base) * stride[at->stream] + at->offset,
                            in[at->reg]);
        }
        if (!nv2a_vsh_run((const float (*)[4])in, &out))
            return 0;
        w = out.pos[3];
        o->x = view->x + (out.pos[0] + 1.0f) * 0.5f * view->width;
        o->y = view->y + (1.0f - out.pos[1]) * 0.5f * view->height;
        o->z = view->min_z + out.pos[2] * (view->max_z - view->min_z);
        o->rhw = w != 0.0f ? 1.0f / w : 1.0f;
        o->diffuse = vprog_color(out.d0);
        out.d1[3] = out.fog[0];                 /* a pre-transformed vertex's fog is specular alpha */
        o->specular = vprog_color(out.d1);
        for (k = 0; k < 4; k++) {
            o->t[k][0] = out.tex[k][0];
            o->t[k][1] = out.tex[k][1];
        }
    }
    return 1;
}

/* Draws s_vout[0..vertices) (indexed when idx is set) with the layer's FVF
 * set to the transformed layout for the draw, and the game's put back. */
static void vprog_draw(VideoPrimitive pt, unsigned count, unsigned vertices, const uint16_t *idx)
{
    uint32_t game_fvf = s_fvf;
    const void *v;

    s_fvf = VPROG_FVF;
    v = bridge_vertices((const uint8_t *)s_vout, vertices, sizeof(VprogVertex));
    video_SetVertexFormat(VPROG_FVF);
    if (idx)
        video_DrawIndexed(pt, vertices, count, idx, v,
                                              sizeof(VprogVertex));
    else
        video_Draw(pt, count, v, sizeof(VprogVertex));
    s_fvf = game_fvf;
    if (s_fvf)
        video_SetVertexFormat(s_fvf);
    bridge_pick(idx ? "indexed" : "vertices");
    s_vp_draws++;
}

/* ── Vertex programs on the GPU ────────────────────────────── */

/* With ROBOTECH_VP_GPU=1 the programs run on the GPU instead: the backend makes a shader of the program
 * in program memory from the slot a draw runs it from, read with the selected declaration
 * (video_ProgramDraw; the first backend writes HLSL, vertex_program_hlsl.c), which computes what the CPU
 * path above hands the fixed pipeline. What is the game's is gathered here: where each stream the
 * declaration reads is and how much of it the draw reads, the constants and the linear textures whose
 * coordinates are divided. A program the backend cannot run is drawn on the CPU, as without the
 * variable. */
static int vprog_gpu_on(void)
{
    static int on = -1;

    if (on < 0) {
        const char *e = getenv("ROBOTECH_VP_GPU");
        on = e && *e && *e != '0';
    }
    return on;
}

/* Draws vertices [first, first + count) of the selected program's streams, offset by base, as
 * vprog_transform reads them, as `prims` primitives of pt; through idx (indices from vertex 0, as
 * vprog_draw's) when it is set. Returns 0 when the CPU path is to draw it: the variable is off, or the
 * backend could not make the program's shader. */
static int vprog_gpu_draw(VideoPrimitive pt, unsigned prims, uint32_t first, uint32_t count, uint32_t base,
                          const uint16_t *idx, uint32_t up_data, uint32_t up_stride)
{
    VideoProgramDraw d;
    uint32_t span[VIDEO_STREAMS] = { 0 };
    unsigned k;
    int a;

    if (!vprog_gpu_on() || !s_vprog)
        return 0;
    memset(&d, 0, sizeof d);
    /* each stream's bytes: up to the end of its last attribute in the last vertex */
    for (a = 0; a < s_vprog->nattr; a++) {
        const VprogAttr *in = &s_vprog->attr[a];
        uint32_t st = in->stream, end = in->offset + vsdt_size(in->type);

        if (!d.stream[st] && !(d.stream[st] = vprog_stream(st, up_data, up_stride, &d.stride[st]))) {
            s_vp_failed++;
            return 1;
        }
        if (end > span[st])
            span[st] = end;
    }
    for (k = 0; k < VIDEO_STREAMS; k++)
        if (d.stream[k])
            d.stream_bytes[k] = (count - 1) * d.stride[k] + span[k];
    d.program = (const uint32_t (*)[4])s_vsh_words[s_vsh_start];
    d.slots = (int)(NV2A_VSH_SLOTS - s_vsh_start);
    d.inputs = s_vprog->attr;
    d.input_count = s_vprog->nattr;
    d.declaration = s_vprog;
    d.changed = &s_vsh_changed;
    d.handle = s_vprog->handle;
    d.start = s_vsh_start;
    d.constants = (const float (*)[4])s_vsh_constants;
    d.constant_count = NV2A_VSH_CONSTANTS;
    d.constants_changed = &s_vsh_constants_changed;
    d.primitive = pt;
    d.count = prims;
    d.first = first;
    d.vertex_count = count;
    d.base = base;
    d.indices = idx;
    /* the coordinate sets bridge_vertices divides */
    for (k = 0; k < BRIDGE_STAGES; k++) {
        BridgeTexture *t = s_stage[k];

        d.texture_set[k] = s_tci[k] < 4 && t && t->pitch ? s_tci[k] : 4u;
        d.texture_size[k][0] = t ? (float)t->width : 1.0f;
        d.texture_size[k][1] = t ? (float)t->height : 1.0f;
    }
    switch (video_ProgramDraw(&d)) {
    case VIDEO_PROGRAM_NOT_RUN:
        return 0;
    case VIDEO_PROGRAM_FAILED:
        s_vp_failed++;
        return 1;
    }
    bridge_pick(idx ? "indexed" : "vertices");
    s_vp_draws++;
    s_vp_gpu_draws++;
    return 1;
}

/* ── The game's own pushbuffer writes ──────────────────────── */

/* D3DDevice_BeginPush_4(Count) hands the game a pointer into the pushbuffer
 * (its return value) and D3DDevice_EndPush(pPush) takes back where it
 * stopped: in between the game wrote NV2A commands itself, which no D3D entry
 * shows. Measured on the menu: 19 a frame, every one SET_BEGIN_END(primitive),
 * INLINE_ARRAY(vertices), SET_BEGIN_END(0) -- an immediate-mode draw, which
 * is how the engine draws everything 2D (the backdrop, the boxes, the text).
 * The vertices are laid out as the FVF in force, and NV2A numbers its
 * primitives as the XDK does, so each becomes a DrawPrimitiveUP.
 * ROBOTECH_D3D11_PUSH=1 also counts what was pushed, by method, every two
 * seconds: what a fuller decoder would have to cover. */
#undef NV097_SET_BEGIN_END
#undef NV097_INLINE_ARRAY
#define NV097_SET_BEGIN_END  0x17FCu
#define NV097_INLINE_ARRAY   0x1818u

static uint32_t s_push_start;
static uint32_t *s_inline;              /* one Begin/End's inline vertices */
static size_t s_inline_cap;

static unsigned fvf_size(uint32_t fvf)
{
    unsigned floats[8], size = fvf_texcoords(fvf, floats), k;

    for (k = 0; k < 8; k++)
        size += floats[k] * 4;
    return size;
}

/* ROBOTECH_D3D11_TRACE=1: what the first draws with each texture look like,
 * for telling a sampling problem from a state one without guessing. */
static void trace_draw(const char *what, uint32_t prim, unsigned vertices, unsigned stride, const uint8_t *v)
{
    static int on = -1;
    static uint32_t seen[64];
    static int nseen;
    const uint32_t *ts = (const uint32_t *)guest_ptr(XB_TEXTURE_STATE_VA);
    uint32_t va = s_stage[0] ? s_stage[0]->va : 0;
    int i;

    if (xform_frame())
        fprintf(stderr, "[XFORM] draw %s prim %u, %u vertices, FVF 0x%X, texture 0x%08X, from 0x%08X, to %s;"
                " COLOROP %u %u %u ALPHAOP %u %u %u, TFACTOR %08X, BLEND %u %X %X, COLORWRITE %X, Z %u %X %u,"
                " FOG %u %u %08X %g-%g %g range %u, LIGHTING %u SPECULAR %u\n",
                what, prim, vertices, s_fvf, va, guest32(g_esp), s_target ? "a texture" : "the back buffer",
                ts[12], ts[14], ts[15], ts[16], ts[18], ts[19], s_rs_sent[148], s_rs_sent[59], s_rs_sent[62],
                s_rs_sent[63], s_rs_sent[67], s_rs_sent[143], s_rs_sent[57], s_rs_sent[64],
                s_rs_sent[92], s_rs_sent[93], s_rs_sent[138], rs_float(94), rs_float(95), rs_float(96),
                s_rs_sent[97], s_rs_sent[102], s_rs_sent[103]);
    if (!v)
        return;                         /* a vertex program's draw: no FVF vertices to show */
    if (on < 0) {
        const char *e = getenv("ROBOTECH_D3D11_TRACE");
        on = e && *e == '1';
    }
    if (!on)
        return;
    if (!va) {
        /* Untextured: the colour is the point (a fade, a letterbox bar), and
         * for a pushed draw, who pushed it (EndPush's return address). Each
         * (caller, colour) once. */
        static uint32_t pairs[256][2];
        static int npairs;
        static const unsigned pos_bytes[8] = { 0, 12, 16, 16, 20, 24, 28, 0 };
        unsigned off = pos_bytes[(s_fvf >> 1) & 7u] + ((s_fvf & VIDEO_FVF_NORMAL) ? 12 : 0) + ((s_fvf & 0x20u) ? 4 : 0);
        uint32_t c = 0;
        if (s_fvf & VIDEO_FVF_DIFFUSE)
            memcpy(&c, v + off, 4);
        for (i = 0; i < npairs; i++)
            if (pairs[i][0] == s_push_caller && pairs[i][1] == c)
                return;
        if (npairs == 256)
            return;
        pairs[npairs][0] = s_push_caller;
        pairs[npairs++][1] = c;
        fprintf(stderr, "[TRACE] %s untextured prim %u, %u vertices, FVF 0x%X, diffuse %08X, from 0x%08X\n  stack:",
                what, prim, vertices, s_fvf, c, s_push_caller);
        {
            /* Return addresses into the game's code, innermost first: a
             * scan, not a frame walk (the code is frame-pointer-less). */
            uint32_t sp, shown = 0;
            for (sp = g_esp; sp < g_esp + 0x400 && shown < 12; sp += 4) {
                uint32_t w = guest32(sp);
                if (w >= 0x00011000u && w < 0x00155400u) {
                    fprintf(stderr, " %08X", w);
                    shown++;
                }
            }
            fprintf(stderr, "\n");
        }
        return;
    }
    if (nseen >= 64)
        return;
    for (i = 0; i < nseen; i++)
        if (seen[i] == va)
            return;
    seen[nseen++] = va;
    fprintf(stderr, "[TRACE] %s prim %u, %u vertices of %u bytes, FVF 0x%X; stage 0 texture 0x%08X",
            what, prim, vertices, stride, s_fvf, va);
    if (s_stage[0])
        fprintf(stderr, " %ux%u fmt 0x%02X%s", s_stage[0]->width, s_stage[0]->height,
                (unsigned)s_stage[0]->format, s_stage[0]->pitch ? " linear" : "");
    fprintf(stderr, "; COLOROP %u ARG1 %u ARG2 %u, ALPHAOP %u ARG1 %u ARG2 %u; TCI 0x%X, TEXTURETRANSFORMFLAGS 0x%X\n",
            ts[12], ts[14], ts[15], ts[16], ts[18], ts[19], ts[XB_TSS_TEXCOORDINDEX], ts[XB_TSS_TEXTURETRANSFORMFLAGS]);
    {
        const uint32_t *rs = s_rs_sent;      /* as last sent, simple states included */
        fprintf(stderr, "  sent: ZFUNC %X ALPHABLEND %u SRC %X DEST %X ALPHATEST %u ALPHAFUNC %X REF %u"
                " ZWRITE %u ZENABLE %u CULL %X LIGHTING %u VERTEXBLEND %u\n", rs[57], rs[59], rs[62], rs[63],
                rs[60], rs[58], rs[61], rs[64], rs[143], rs[147], rs[102],
                ((const uint32_t *)guest_ptr(XB_RENDER_STATE_VA))[137]);
    }
    fprintf(stderr, "  first vertex:");
    for (i = 0; i < (int)(stride / 4) && i < 10; i++) {
        float f;
        memcpy(&f, v + 4 * i, 4);
        fprintf(stderr, " %g", f);
    }
    fprintf(stderr, "\n");
}

static void push_draw(uint32_t prim, const uint32_t *words, size_t n)
{
    static int skip = -1;
    unsigned stride, vertices, count;
    VideoPrimitive pt;

    if (skip < 0) {
        const char *e = getenv("ROBOTECH_D3D11_NOPUSH");     /* debugging: leave them out */
        skip = e && *e == '1';
    }
    if (skip || !s_fvf || !n)
        return;
    stride = fvf_size(s_fvf);
    vertices = (unsigned)(n * 4 / stride);
    if (!stride || !bridge_primitive(prim, vertices, &pt, &count) || !count)
        return;
    if (!bridge_before_draw())
        return;
    trace_draw("pushed", prim, vertices, stride, (const uint8_t *)words);
    video_Draw(pt, count,
                                   bridge_vertices((const uint8_t *)words, vertices, stride), stride);
    bridge_pick("pushed");
    s_push_draws++;
}

static void push_count(uint32_t method)
{
    static int on = -1;
    static unsigned counts[0x800];
    static uint32_t last;
    uint32_t now;

    if (on < 0) {
        const char *e = getenv("ROBOTECH_D3D11_PUSH");
        on = e && *e == '1';
    }
    if (!on)
        return;
    counts[(method >> 2) & 0x7FF]++;
    now = ticks_ms();
    if (!last)
        last = now;
    if (now - last >= 2000) {
        unsigned i, shown = 0;
        fprintf(stderr, "[PUSH] methods:");
        for (i = 0; i < 0x800 && shown < 24; i++)
            if (counts[i]) {
                fprintf(stderr, " %03X x%u", i << 2, counts[i]);
                shown++;
            }
        fprintf(stderr, "\n");
        memset(counts, 0, sizeof counts);
        last = now;
    }
}

static void do_EndPush(void)
{
    uint32_t p, end = arg(0), prim = 0;
    size_t have = 0;

    if (!video_Ready() || !s_push_start || end <= s_push_start || end - s_push_start > 0x100000) {
        s_push_start = 0;
        return;
    }
    s_push_caller = guest32(g_esp);
    for (p = s_push_start; p < end; ) {
        uint32_t h = guest32(p), n = (h >> 18) & 0x7FFu, m = h & 0x1FFCu, i;

        if (h & 0x20000000u || (h & 3u) == 1 || !n)       /* a jump or a call: not expected here */
            break;
        push_count(m);
        if (m == NV097_SET_BEGIN_END) {
            uint32_t v = guest32(p + 4);
            if (v == 0) {
                push_draw(prim, s_inline, have);
                prim = 0;
            } else {
                prim = v;
            }
            have = 0;
        } else if (m == NV097_INLINE_ARRAY && prim) {
            if (have + n > s_inline_cap) {
                size_t cap = (have + n) * 2;
                uint32_t *grown = (uint32_t *)realloc(s_inline, cap * 4);
                if (!grown)
                    break;
                s_inline = grown;
                s_inline_cap = cap;
            }
            for (i = 0; i < n; i++)
                s_inline[have + i] = guest32(p + 4 + 4 * i);
            have += n;
        }
        p += 4 + 4 * n;
    }
    s_push_start = 0;
}

/* D3DDevice_SetStreamSource(StreamNumber, pStreamData, Stride). Stream 0 is
 * the one an FVF draw reads; the others only serve vertex programs. */
static void do_SetStreamSource(void)
{
    if (video_Ready() && arg(0) < 16) {
        s_streams[arg(0)].va = arg(1);
        s_streams[arg(0)].stride = arg(2);
    }
    if (video_Ready() && arg(0) == 0) {
        s_stream_va = arg(1);
        s_stream_stride = arg(2);
    }
}

/* D3DDevice_SetIndices(pIndexData, BaseVertexIndex): the XDK's indexed draw
 * takes its indices as a pointer, so only the base vertex matters here. */
static void do_SetIndices(void)
{
    if (video_Ready())
        s_base_vertex = arg(1);
}

/* The vertices stream 0 points at: a D3DVertexBuffer, whose Data is the
 * physical address of the vertices, like a texture's. */
static const uint8_t *stream_vertices(void)
{
    if (!s_stream_va)
        return NULL;
    return (const uint8_t *)guest_ptr(phys_va(guest32(s_stream_va + XB_RES_DATA)));
}

/* D3DDevice_DrawVertices(PrimitiveType, StartVertex, VertexCount). */
static void do_DrawVertices(void)
{
    uint32_t xbtype = arg(0), start = arg(1), vertices = arg(2);
    const uint8_t *vb = stream_vertices();
    VideoPrimitive pt;
    unsigned count;

    if (!video_Ready() || !bridge_primitive(xbtype, vertices, &pt, &count) || !count)
        return;
    if (s_vprog) {
        if (!bridge_before_draw())
            return;
        trace_draw("vertices (program)", xbtype, vertices, 0, NULL);
        if (vprog_gpu_draw(pt, count, 0, vertices, start, NULL, 0, 0))
            return;
        if (vprog_transform(0, vertices, start, 0, 0))
            vprog_draw(pt, count, vertices, NULL);
        else
            s_vp_failed++;
        return;
    }
    if (!vb || !s_stream_stride || !bridge_before_draw())
        return;
    vb += (size_t)start * s_stream_stride;
    trace_draw("vertices", xbtype, vertices, s_stream_stride, vb);
    video_Draw(pt, count, bridge_vertices(vb, vertices, s_stream_stride),
                                   s_stream_stride);
    bridge_pick("vertices");
    s_draws++;
}

/* D3DDevice_DrawIndexedVertices(PrimitiveType, VertexCount, pIndexData):
 * VertexCount is the number of 16-bit indices, which index from the base
 * vertex SetIndices gave. */
static void do_DrawIndexedVertices(void)
{
    uint32_t xbtype = arg(0), indices = arg(1), ib = arg(2);
    const uint8_t *vb = stream_vertices();
    const uint16_t *idx = (const uint16_t *)guest_ptr(ib);
    VideoPrimitive pt;
    unsigned count, i, lo = 0xFFFF, hi = 0;

    if (!video_Ready() || !idx || !bridge_primitive(xbtype, indices, &pt, &count) || !count)
        return;
    if (!s_vprog && (!vb || !s_stream_stride))
        return;
    if (!bridge_before_draw())
        return;
    for (i = 0; i < indices; i++) {
        if (idx[i] < lo) lo = idx[i];
        if (idx[i] > hi) hi = idx[i];
    }
    if (s_vprog) {
        trace_draw("indexed (program)", xbtype, hi + 1, 0, NULL);
        if (vprog_gpu_draw(pt, count, lo, hi - lo + 1, s_base_vertex, idx, 0, 0))
            return;
        if (vprog_transform(lo, hi - lo + 1, s_base_vertex, 0, 0))
            vprog_draw(pt, count, hi + 1, idx);
        else
            s_vp_failed++;
        return;
    }
    vb += (size_t)s_base_vertex * s_stream_stride;
    trace_draw("indexed", xbtype, hi + 1, s_stream_stride, vb + (size_t)lo * s_stream_stride);
    /* The range starts at vertex 0, not at the lowest index: the layer's
     * DrawIndexedPrimitiveUP copies NumVertices vertices from the start of
     * the data whatever MinVertexIndex says, so a range from `lo` left the
     * top of the indices pointing past what it copied, and every part of
     * the menu's Valkyrie that did not start at index 0 came out mangled. */
    (void)lo;
    video_DrawIndexed(pt, hi + 1, count, idx, bridge_vertices(vb, hi + 1, s_stream_stride), s_stream_stride);
    bridge_pick("indexed");
    s_draws++;
}

/* ── What the entries leave in the game's memory ───────────── */

static void put32(uint32_t va, uint32_t value)
{
    if (va)
        *(volatile uint32_t *)((uintptr_t)va + g_xbox_mem_offset) = value;
}

/* The game's memory to write in: the state arrays, what an entry copies out. */
static void *guest_rw(uint32_t va)
{
    return (void *)((uintptr_t)va + g_xbox_mem_offset);
}

/* An entry's return: the value in eax, and the return address and the `args` arguments on the stack
 * popped. The XDK's entries are stdcall; the fastcall ones take their first two in ecx and edx. */
static void ret(uint32_t value, unsigned args)
{
    g_eax = value;
    g_esp += 4u + 4u * args;
}

/* The render states Direct3D starts with, D3DRS 57 to 165 (the ones below are the pixel shader's, left
 * alone), in the XDK's values; 0xDEADBEEF marks the three it does not set. */
#define XB_RS_FIRST_DEFAULT 57
static const uint32_t s_rs_defaults[XB_RS_MAX - XB_RS_FIRST_DEFAULT] = {
    0x00000203u, 0x00000207u, 0x00000000u, 0x00000000u, 0x00000000u, 0x00000001u, /* 57 */
    0x00000000u, 0x00000001u, 0x00000000u, 0x00001D01u, 0x01010101u, 0x00001E00u, /* 63 */
    0x00001E00u, 0x00000207u, 0x00000000u, 0xFFFFFFFFu, 0xFFFFFFFFu, 0x00008006u, /* 69 */
    0x00000000u, 0x00000004u, 0x00000000u, 0x00000000u, 0x00000000u, 0x00000000u, /* 75 */
    0x00000000u, 0x00000001u, 0x00000000u, 0x00000000u, 0x00000000u, 0x00000000u, /* 81 */
    0x00000000u, 0x00000000u, 0x00000000u, 0x00000000u, 0x00000000u, 0x00000000u, /* 87 */
    0x00000000u, 0x00000000u, 0x3F800000u, 0x3F800000u, 0x00000000u, 0x00000000u, /* 93 */
    0x00000000u, 0x00000000u, 0x00000000u, 0x00000001u, 0x00000000u, 0x00000001u, /* 99 */
    0x00000001u, 0x00000002u, 0x00000001u, 0x00000000u, 0x00000000u, 0x00000002u, /* 105 */
    0x00000001u, 0x00000000u, 0x00000000u, 0x00000000u, 0x00000000u, 0x3F800000u, /* 111 */
    0x00000000u, 0x00000000u, 0x00000000u, 0x3F800000u, 0x00000000u, 0x00000000u, /* 117 */
    0x42800000u, 0x00000000u, 0x3F800000u, 0xDEADBEEFu, 0xDEADBEEFu, 0x00000000u, /* 123 */
    0x00000000u, 0x00000000u, 0x00000000u, 0x00000000u, 0x00000000u, 0x00000000u, /* 129 */
    0x00000000u, 0x00000000u, 0x00000000u, 0x00000000u, 0x00001B02u, 0x00001B02u, /* 135 */
    0x00000000u, 0x00000000u, 0x00000002u, 0x00000000u, 0x00001E00u, 0x00000900u, /* 141 */
    0x00000901u, 0xFFFFFFFFu, 0x00000000u, 0x00000000u, 0x00000000u, 0x00000001u, /* 147 */
    0xFFFFFFFFu, 0xDEADBEEFu, 0x00000000u, 0x00000200u, 0x3F800000u, 0x00000000u, /* 153 */
    0x00000001u, 0x00000000u, 0x00000001u, 0x00000001u, 0x00000000u, 0x00000000u, /* 159 */
    0x00000000u,                                                             /* 165 */
};

/* And the texture-stage states, the same for the four stages but for TEXCOORDINDEX (28), which is the
 * stage's number, and the first stage's COLOROP (12, MODULATE) and ALPHAOP (16, SELECTARG1). */
static const uint8_t s_ts_defaults[XB_TSS_MAX] = {
    1, 1, 1, 1, 1, 0, 0, 0, 1, 0, 0, 0, 1, 1, 2, 1,
    1, 1, 2, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
};

#define XB_RS_ZBIAS                 149
#define XB_RS_ZENABLE               143
#define XB_RS_FRONTFACE_ENTRY       146
#define XB_RS_MULTISAMPLEMODE       154
#define XB_RS_MULTISAMPLERTMODE     155
#define XB_TSS_COLOROP              12
#define XB_TSS_ALPHAOP              16

static const float s_identity[16] = { 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 };
/* The viewport Direct3D sets with a render target: all of it, whatever its size. */
static const VideoViewport s_whole_target = { 0, 0, 0x7FFFFFFFu, 0x7FFFFFFFu, 0.0f, 1.0f };

static uint32_t float_bits(float f)
{
    uint32_t bits;

    memcpy(&bits, &f, sizeof bits);
    return bits;
}

/* A render state set from inside Direct3D (its defaults, ZBIAS's five, Swap's), as the XDK's own
 * SetRenderState sets it: written to the game's array, and a simple one sent besides, which here is the
 * bridge keeping it. */
static void set_render_state(uint32_t index, uint32_t value);

/* D3DRS_ZBIAS is five polygon offset states: the two factors from the bias, and the offset on for
 * points, lines and fills while the bias is not zero. */
static void set_zbias(uint32_t value)
{
    uint32_t on = value != 0;

    set_render_state(77, float_bits((float)(-(double)value * 0.25)));
    set_render_state(78, float_bits((float)-(double)value));
    set_render_state(79, on);
    set_render_state(80, on);
    set_render_state(81, on);
    ((uint32_t *)guest_rw(XB_RENDER_STATE_VA))[XB_RS_ZBIAS] = value;
}

static void set_render_state(uint32_t index, uint32_t value)
{
    if (index == XB_RS_ZBIAS) {
        set_zbias(value);
        return;
    }
    if (index < XB_RS_SIMPLE_MAX && s_simple_method[index]) {
        s_simple[index] = value;
        s_simple_set[index] = 1;
    }
    ((uint32_t *)guest_rw(XB_RENDER_STATE_VA))[index] = value;
}

/* Where the game draws. Each surface drawn to is held while it is, and a new target takes the whole of
 * it for its viewport. */
static void set_render_target(uint32_t target, uint32_t depth, const VideoViewport *viewport)
{
    VideoViewport vp = *viewport;
    uint32_t old;

    if (!target)
        target = s_render_target;      /* none given: the one there is */
    d3dres_HoldSurface(target);
    old = s_render_target;
    s_render_target = target;
    d3dres_DropSurface(old);
    old = s_depth_stencil;
    s_depth_stencil = depth;
    d3dres_DropSurface(old);
    d3dres_HoldSurface(depth);
    bridge_set_viewport(&vp);
}

/* The state a new device has: identity transforms, the render states' and the stages' defaults. */
static void default_state(void)
{
    uint32_t *ts = (uint32_t *)guest_rw(XB_TEXTURE_STATE_VA);
    uint32_t i, stage;

    for (i = 0; i < 10; i++)
        bridge_set_transform(i, s_identity);
    for (i = XB_RS_FIRST_DEFAULT; i < XB_RS_MAX; i++)
        if (s_rs_defaults[i - XB_RS_FIRST_DEFAULT] != 0xDEADBEEFu)
            set_render_state(i, s_rs_defaults[i - XB_RS_FIRST_DEFAULT]);
    set_render_state(XB_RS_ZENABLE, s_auto_depth != 0);
    for (stage = 0; stage < BRIDGE_STAGES; stage++) {
        for (i = 0; i < XB_TSS_MAX; i++)
            ts[stage * XB_TSS_MAX + i] = s_ts_defaults[i];
        ts[stage * XB_TSS_MAX + XB_TSS_TEXCOORDINDEX] = stage;
    }
    ts[XB_TSS_COLOROP] = 4;
    ts[XB_TSS_ALPHAOP] = 2;
}

/* The linear twin of a format, which the device's own surfaces have. */
static uint32_t linear_format(uint32_t format)
{
    switch (format) {
    case 0x05: return 0x11;     /* R5G6B5 */
    case 0x06: return 0x12;     /* A8R8G8B8 */
    case 0x07: return 0x1E;     /* X8R8G8B8 */
    case 0x2A: return 0x2E;     /* D24S8 */
    case 0x2C: return 0x30;     /* D16 */
    }
    return format;
}

/* ── The device ────────────────────────────────────────────── */

/* Direct3DCreate8(SDKVersion): the XDK's is a constant, not an object. */
void d3d11_Direct3DCreate8(void)
{
    ret(1, 1);
}

/* Direct3D_CreateDevice(Adapter, DeviceType, hFocusWindow, BehaviorFlags, pPresentationParameters,
 * ppReturnedDeviceInterface). The screen is opened from the game's presentation parameters, read a
 * field at a time; the device's two surfaces are made (the back buffer as many times the screen as the
 * antialiasing takes samples across and down, and the depth buffer with it), each with the reference
 * the device keeps; and the state starts as the XDK's device starts it: the vertex format XYZ, the back
 * buffer as the target, the defaults, and the depth and the stencil cleared. */
void d3d11_CreateDevice(void)
{
    uint32_t behavior = arg(3), pp = arg(4), out = arg(5), across, down, i;
    VideoMode mode;

    memset(&mode, 0, sizeof mode);
    mode.width = guest32(pp + 0x00);
    mode.height = guest32(pp + 0x04);
    mode.color_format = guest32(pp + 0x08);
    mode.back_buffers = guest32(pp + 0x0C);
    mode.multisample = guest32(pp + 0x10);
    mode.swap_effect = guest32(pp + 0x14);
    mode.depth = guest32(pp + 0x20);
    mode.depth_format = guest32(pp + 0x24);
    mode.flags = guest32(pp + 0x28);
    mode.refresh_hz = guest32(pp + 0x2C);
    mode.interval = guest32(pp + 0x30);
    if (d3d11_BridgeOn())
        video_Open(&mode);

    s_device_refs = 1;
    s_pure_device = (behavior & XB_CREATE_PUREDEVICE) != 0;
    s_screen_width = mode.width;
    s_screen_height = mode.height;
    for (i = 0; i < 256; i++)
        s_gamma[i] = s_gamma[256 + i] = s_gamma[512 + i] = (uint8_t)i;
    d3dres_OnDestroy(bridge_forget);

    across = (mode.multisample >> 4) & 0xFu;
    down = mode.multisample & 0xFu;
    if (!across)
        across = 1;
    if (!down)
        down = 1;
    s_back_buffer = d3dres_CreateDeviceSurface(mode.width * across, mode.height * down,
                                               linear_format(mode.color_format));
    s_auto_depth = mode.depth ? d3dres_CreateDeviceSurface(mode.width * across, mode.height * down,
                                                           linear_format(mode.depth_format)) : 0;
    if (s_back_buffer)
        d3dres_AddRef(s_back_buffer);
    if (s_auto_depth)
        d3dres_AddRef(s_auto_depth);

    bridge_set_vertex_shader(2);        /* D3DFVF_XYZ */
    set_render_target(s_back_buffer, s_auto_depth, &s_whole_target);
    default_state();
    bridge_clear(0, 0, XB_CLEAR_ZBUFFER | XB_CLEAR_STENCIL, 0, float_bits(1.0f), 0);

    put32(out, XB_DEVICE_VA);
    ret(0, 6);
}

/* D3DDevice_Release(): the count left. The last one closes the device; the port has nothing of the
 * console's to give back, and the process ends soon after. */
void d3d11_Release(void)
{
    if (s_device_refs)
        s_device_refs--;
    ret(s_device_refs, 0);
}

/* D3DDevice_SetRenderTarget(pRenderTarget, pNewZStencil). */
void d3d11_SetRenderTarget(void)
{
    set_render_target(arg(0), arg(1), &s_whole_target);
    ret(0, 2);
}

/* D3DDevice_GetRenderTarget2(): the surface drawn to, with a reference for the caller. */
void d3d11_GetRenderTarget2(void)
{
    if (s_render_target)
        d3dres_AddRef(s_render_target);
    ret(s_render_target, 0);
}

/* D3DDevice_GetDepthStencilSurface2(): the same for the depth buffer; 0 when there is none. */
void d3d11_GetDepthStencilSurface2(void)
{
    if (s_depth_stencil)
        d3dres_AddRef(s_depth_stencil);
    ret(s_depth_stencil, 0);
}

/* D3DDevice_SetGammaRamp(dwFlags, pRamp): the screen's from the next frame shown, and given back by
 * GetGammaRamp. The flags say whether the console waits for the vertical blank. */
void d3d11_SetGammaRamp(void)
{
    if (arg(1)) {
        memcpy(s_gamma, guest_ptr(arg(1)), sizeof s_gamma);
        video_SetGamma(s_gamma);
    }
    ret(0, 2);
}

/* D3DDevice_GetGammaRamp(pRamp). */
void d3d11_GetGammaRamp(void)
{
    if (arg(0))
        memcpy(guest_rw(arg(0)), s_gamma, sizeof s_gamma);
    ret(0, 1);
}

/* D3DDevice_Clear(Count, pRects, Flags, Color, Z, Stencil). */
void d3d11_Clear(void)
{
    bridge_clear(arg(0), arg(1), arg(2), arg(3), arg(4), arg(5));
    ret(0, 6);
}

/* What the console's Swap leaves changed, besides showing the frame. The back buffer is antialiased, so
 * the XDK copies it to the screen with a draw of its own, for which it sets a target, a texture and
 * nineteen render states, and puts back what was there: the target and the viewport the device kept (cut
 * to the target, bridge_set_viewport), the first stage's texture, and the states from the game's array.
 * A pure device (the game's) never reads a simple state back, and the array keeps none the game sets
 * with SetRenderState_Simple: so after each Swap the six simple states among the nineteen are the
 * array's again, on the console as here, until the game sets them. */
static void bridge_after_swap(void)
{
    /* DITHERENABLE, ALPHATESTENABLE, ALPHABLENDENABLE, COLORWRITEENABLE and two the bridge does not use */
    static const uint8_t restored[] = { 65, 60, 59, 67, 83, 76 };
    const uint32_t *rs = (const uint32_t *)guest_ptr(XB_RENDER_STATE_VA);
    VideoViewport vp = s_device_viewport;
    size_t i;

    if (s_pure_device)
        for (i = 0; i < sizeof restored; i++) {
            s_simple[restored[i]] = rs[restored[i]];
            s_simple_set[restored[i]] = 1;
        }
    bridge_set_viewport(&vp);
    bridge_set_texture(0, s_stage_va[0]);
}

/* D3DDevice_Swap(Flags): the frame shown; returns the count of them. */
void d3d11_Swap(void)
{
    bridge_present(arg(0));
    bridge_after_swap();
    ret(++s_swaps, 1);
}

/* ── Render states and texture-stage states ────────────────── */

/* D3DDevice_SetRenderState_Simple(Method, Value), fastcall with nothing on the stack: a state the
 * console's GPU takes as it is, named by the method that sets it. The XDK only sends it; the bridge
 * keeps its own copy for the draws. */
void d3d11_SetRenderStateSimple(void)
{
    bridge_simple_state(g_ecx, g_edx);
    ret(0, 0);
}

/* D3DDevice_SetRenderState_<state>(Value), the thirty states with an entry of their own (D3DRS 136 to
 * 165): the value goes to the game's array, where the draws read it. Four do more. FRONTFACE has the
 * cull mode worked out again, which leaves the array as it is. ZBIAS is five other states. The two
 * multisample modes set the render target again when it is the one they are about (the back buffer for
 * MULTISAMPLEMODE, any other for MULTISAMPLERENDERTARGETMODE), and with it the viewport the device
 * kept. */
void d3d11_SetRenderState(int index)
{
    uint32_t value = arg(0);
    VideoViewport vp = s_device_viewport;

    if (index == XB_RS_ZBIAS)
        set_zbias(value);
    else
        ((uint32_t *)guest_rw(XB_RENDER_STATE_VA))[index] = value;
    if ((index == XB_RS_MULTISAMPLEMODE && s_render_target == s_back_buffer)
            || (index == XB_RS_MULTISAMPLERTMODE && s_render_target != s_back_buffer))
        bridge_set_viewport(&vp);
    ret(0, 1);
}

/* D3DDevice_SetTextureState_TexCoordIndex, _BorderColor and _ColorKeyColor(Stage, Value): the value to
 * the game's texture-stage array (states 28, 29 and 30), where the game also writes TEXCOORDINDEX
 * itself, without this call (the training's shadow, a camera-space position), and where the draws read
 * it. */
void d3d11_SetTextureState(int state)
{
    uint32_t stage = arg(0);

    if (stage < BRIDGE_STAGES)
        ((uint32_t *)guest_rw(XB_TEXTURE_STATE_VA))[stage * XB_TSS_MAX + (uint32_t)state] = arg(1);
    ret(0, 2);
}

/* D3DDevice_SetTextureState_BumpEnv(Stage, Type, Value). */
void d3d11_SetTextureStateBumpEnv(void)
{
    uint32_t stage = arg(0), type = arg(1);

    if (stage < BRIDGE_STAGES && type < XB_TSS_MAX)
        ((uint32_t *)guest_rw(XB_TEXTURE_STATE_VA))[stage * XB_TSS_MAX + type] = arg(2);
    ret(0, 3);
}

/* ── Transforms, viewport, material, lights ────────────────── */

/* D3DDevice_SetTransform(State, pMatrix). */
void d3d11_SetTransform(void)
{
    if (arg(1))
        bridge_set_transform(arg(0), (const float *)guest_ptr(arg(1)));
    ret(0, 2);
}

/* D3DDevice_SetViewport(pViewport). */
void d3d11_SetViewport(void)
{
    if (arg(0))
        bridge_set_viewport((const VideoViewport *)guest_ptr(arg(0)));
    ret(0, 1);
}

/* D3DDevice_SetMaterial(pMaterial). */
void d3d11_SetMaterial(void)
{
    do_SetMaterial();
    ret(0, 1);
}

static int light_given(uint32_t index)
{
    return index < sizeof s_light_set && s_light_set[index];
}

/* D3DDevice_SetLight(Index, pLight): returns S_OK. */
void d3d11_SetLight(void)
{
    uint32_t index = arg(0);

    if (arg(1)) {
        if (index < sizeof s_light_set)
            s_light_set[index] = 1;
        bridge_set_light(index, (const VideoLight *)guest_ptr(arg(1)));
    }
    ret(0, 2);
}

/* D3DDevice_LightEnable(Index, bEnable): returns S_OK. A light never given is given first as Direct3D's
 * default, a white light down +z. */
void d3d11_LightEnable(void)
{
    static const VideoLight white = { 3, { 1, 1, 1, 0 }, { 0 }, { 0 }, { 0 }, { 0, 0, 1 }, 0, 0, { 0 }, 0, 0 };
    uint32_t index = arg(0);

    do_LightEnable();
    if (!light_given(index)) {
        if (index < sizeof s_light_set)
            s_light_set[index] = 1;
        bridge_set_light(index, &white);
    }
    ret(0, 2);
}

/* D3DDevice_SetTexture(Stage, pTexture): the stage's texture is held while it is set, the one that was
 * there let go first. */
void d3d11_SetTexture(void)
{
    uint32_t stage = arg(0), texture = arg(1);

    if (stage < BRIDGE_STAGES) {
        d3dres_Drop(s_stage_va[stage]);
        s_stage_va[stage] = texture;
        d3dres_Hold(texture);
    }
    bridge_set_texture(stage, texture);
    ret(0, 2);
}

/* ── Shaders ───────────────────────────────────────────────── */

#define XB_E_OUTOFMEMORY        0x8007000Eu
#define VERTEX_SHADER_BYTES     0x10u       /* the references, flags, the instructions' count */
#define VERTEX_SHADER_SIZE      0x08u
#define PIXEL_SHADER_BYTES      0xFCu       /* the references, a flag, where the definition is, and the definition */
#define PIXEL_SHADER_DEF        0x0Cu
#define PIXEL_SHADER_DEF_BYTES  0xF0u

/* D3DDevice_SetVertexShaderConstant1 and 4 (fastcall, nothing on the stack) and NotInline (the count,
 * in DWORDs, on the stack). */
void d3d11_SetVertexShaderConstant(int count)
{
    do_SetVertexShaderConstant(count);
    ret(0, count ? 0u : 1u);
}

/* D3DDevice_CreateVertexShader(pDeclaration, pFunction, pHandle, Usage): the handle is an object of the
 * game's memory with bit 0 set; the game reads only its size back, through GetVertexShaderSize. Returns
 * S_OK. */
void d3d11_CreateVertexShader(void)
{
    uint32_t function = arg(1), out = arg(2), object = d3dres_Alloc(VERTEX_SHADER_BYTES);

    if (!object) {
        ret(XB_E_OUTOFMEMORY, 4);
        return;
    }
    put32(object, 1);
    put32(object + VERTEX_SHADER_SIZE, function ? guest32(function) >> 16 : 0);
    put32(out, object | 1u);
    do_CreateVertexShaderArgs();
    do_CreateVertexShaderDone();
    ret(0, 4);
}

/* D3DDevice_DeleteVertexShader(Handle): one reference less, and the object gone with the last. */
void d3d11_DeleteVertexShader(void)
{
    uint32_t handle = arg(0), object = handle - 1u, left = guest32(object) - 1u;

    put32(object, left);
    if (!left) {
        Vprog *p = vprog_find(handle);

        if (p)
            p->handle = 0;      /* its record is free; a draw still running it keeps what it has */
        d3dres_Free(object, VERTEX_SHADER_BYTES);
    }
    ret(0, 1);
}

/* D3DDevice_GetVertexShaderSize(Handle, pSize): the program's instructions. */
void d3d11_GetVertexShaderSize(void)
{
    put32(arg(1), guest32(arg(0) - 1u + VERTEX_SHADER_SIZE));
    ret(0, 2);
}

/* D3DDevice_SetVertexShader(Handle). */
void d3d11_SetVertexShader(void)
{
    bridge_set_vertex_shader(arg(0));
    ret(0, 1);
}

/* D3DDevice_LoadVertexShader(Handle, Address). */
void d3d11_LoadVertexShader(void)
{
    do_LoadVertexShader();
    ret(0, 2);
}

/* D3DDevice_SelectVertexShader(Handle, Address). */
void d3d11_SelectVertexShader(void)
{
    do_SelectVertexShader();
    ret(0, 2);
}

/* D3DDevice_SetVertexShaderInput(Handle, StreamCount, pStreamInputs): the vertex buffers named are held
 * until the next call, which lets the last ones go; with no handle there are none. */
void d3d11_SetVertexShaderInput(void)
{
    uint32_t count = arg(0) ? arg(1) : 0, in = arg(2), i;

    if (count > 16)
        count = 16;
    for (i = 0; i < count; i++)
        d3dres_Hold(guest32(in + 12 * i));
    for (i = 0; i < s_input_held_count; i++)
        d3dres_Drop(s_input_held[i]);
    for (i = 0; i < count; i++)
        s_input_held[i] = guest32(in + 12 * i);
    s_input_held_count = count;
    do_SetVertexShaderInput();
    ret(0, 3);
}

/* D3DDevice_CreatePixelShader(pPSDef, pHandle): the definition copied into an object of the game's
 * memory, which is the handle. Returns S_OK. */
void d3d11_CreatePixelShader(void)
{
    uint32_t object = d3dres_Alloc(PIXEL_SHADER_BYTES);

    if (!object) {
        ret(XB_E_OUTOFMEMORY, 2);
        return;
    }
    put32(object, 1);
    put32(object + 4, 1);
    put32(object + 8, object + PIXEL_SHADER_DEF);
    memcpy(guest_rw(object + PIXEL_SHADER_DEF), guest_ptr(arg(0)), PIXEL_SHADER_DEF_BYTES);
    put32(arg(1), object);
    ret(0, 2);
}

/* D3DDevice_SetPixelShader(Handle): not drawn with yet, only noted, so the bridge's log says how many
 * draws are made with one. On a pure device the XDK's leaves the state arrays alone. */
void d3d11_SetPixelShader(void)
{
    do_SetPixelShader();
    ret(0, 1);
}

/* D3DDevice_SetPixelShaderConstant(Register, pConstantData, ConstantCount): kept for when the pixel
 * shaders are drawn with. */
void d3d11_SetPixelShaderConstant(void)
{
    static float constants[16][4];
    uint32_t first = arg(0), count = arg(2);

    if (arg(1) && first < 16 && count <= 16 - first)
        memcpy(constants[first], guest_ptr(arg(1)), count * sizeof constants[0]);
    ret(0, 3);
}

/* ── Drawing ───────────────────────────────────────────────── */

static uint32_t s_stream_held[16];      /* SetStreamSource's vertex buffers, each held while it is set */

/* D3DDevice_SetStreamSource(StreamNumber, pStreamData, Stride). */
void d3d11_SetStreamSource(void)
{
    uint32_t stream = arg(0), buffer = arg(1), old;

    if (stream < 16) {
        d3dres_Hold(buffer);
        old = s_stream_held[stream];
        s_stream_held[stream] = buffer;
        d3dres_Drop(old);
    }
    do_SetStreamSource();
    ret(0, 3);
}

/* D3DDevice_SetIndices(pIndexData, BaseVertexIndex). */
void d3d11_SetIndices(void)
{
    uint32_t indices = arg(0), old = s_index_va;

    d3dres_Hold(indices);
    s_index_va = indices;
    d3dres_Drop(old);
    do_SetIndices();
    ret(0, 2);
}

/* D3DDevice_DrawVerticesUP(PrimitiveType, VertexCount, pVertexStreamZeroData, VertexStreamZeroStride). */
void d3d11_DrawVerticesUP(void)
{
    do_DrawVerticesUP();
    ret(0, 4);
}

/* D3DDevice_DrawVertices(PrimitiveType, StartVertex, VertexCount). */
void d3d11_DrawVertices(void)
{
    do_DrawVertices();
    ret(0, 3);
}

/* D3DDevice_DrawIndexedVertices(PrimitiveType, VertexCount, pIndexData). */
void d3d11_DrawIndexedVertices(void)
{
    do_DrawIndexedVertices();
    ret(0, 3);
}

/* D3DDevice_BeginPush_4(Count): room for Count DWORDs of the game's own commands, which EndPush reads.
 * The console's is the pushbuffer itself, with the margin the XDK asks for beside the count; here it is
 * memory nothing else uses, the same for every push. */
void d3d11_BeginPush(void)
{
    uint32_t bytes = arg(0) * 4u + 0x208u;

    if (bytes > s_push_bytes) {
        if (bytes < 0x10000u)
            bytes = 0x10000u;
        s_push_buffer = d3dres_Alloc(bytes);
        s_push_bytes = s_push_buffer ? bytes : 0;
    }
    s_push_start = s_push_buffer;
    ret(s_push_buffer, 1);
}

/* D3DDevice_EndPush(pPush). */
void d3d11_EndPush(void)
{
    do_EndPush();
    ret(0, 1);
}

/* ── Resources ─────────────────────────────────────────────── */

#define XB_LOCK_TILED           0x40u       /* D3DLOCK_TILED: the address through the tiled window */
#define XB_TILED_WINDOW         0xF0000000u

/* D3DDevice_CreateTexture2(Width, Height, Depth, Levels, Usage, Format, D3DResource): the texture, or 0. */
void d3d11_CreateTexture2(void)
{
    ret(d3dres_CreateTexture(arg(0), arg(1), arg(2), arg(3), arg(4), arg(5), arg(6)), 7);
}

/* D3DDevice_CreateVertexBuffer2(Length): the buffer, or 0. */
void d3d11_CreateVertexBuffer2(void)
{
    ret(d3dres_CreateVertexBuffer(arg(0)), 1);
}

/* D3DVertexBuffer_Lock2(pVertexBuffer, Flags): where the vertices are. The console's waits for the GPU
 * to be done with the buffer; here every draw has read it by the time it returns. */
void d3d11_VertexBufferLock2(void)
{
    ret(guest32(arg(0) + D3DRES_DATA) | 0x80000000u, 2);
}

/* D3DTexture_LockRect(pThis, Level, pLockedRect, pRect, Flags): the level's pitch and where its texels
 * are (from pRect's corner when there is one) into pLockedRect. The game writes them after, so the
 * texture is uploaded again before its next draw. */
void d3d11_TextureLockRect(void)
{
    uint32_t texture = arg(0), locked = arg(2), rect = arg(3), bits;
    D3DResLevel at;

    d3dres_Level(texture, arg(1), &at);
    bits = at.bits;
    if (arg(4) & XB_LOCK_TILED)
        bits |= XB_TILED_WINDOW;
    if (rect)
        bits += guest32(rect + 4) * at.pitch + ((at.texel_bits * guest32(rect)) >> 3);
    put32(locked, at.pitch);
    put32(locked + 4, bits);
    bridge_texture_written(texture);
    ret(0, 5);
}

/* D3DTexture_GetSurfaceLevel2(pThis, Level): a surface of the level, which holds the texture; or 0. */
void d3d11_TextureGetSurfaceLevel2(void)
{
    ret(d3dres_CreateLevelSurface(arg(0), arg(1)), 2);
}

/* D3DResource_Release(pThis): the references left. */
void d3d11_ResourceRelease(void)
{
    ret(d3dres_Release(arg(0)), 1);
}
