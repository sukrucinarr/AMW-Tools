/**
 *    Name:        test_video.c
 *    Description: checks of the port's video interface that no scenario can make: a clear of part of the
 *                 target, draws in a viewport that is a part of it, and what the window shows of a frame
 *                 with a gamma ramp
 *    Version:     0.1.0
 *    Created:     30-11-2026
 *    Modified:    30-11-2026
 *    Author:      Sebastian Toyos
 *
 *    build/tests/test_video.exe opens a window, draws through src/video/video.h as the bridge does and
 *    looks at every pixel of the frame. The scenarios hardly clear a part of the screen nor draw in one,
 *    as a match of two players does, and their pictures are the frames as drawn, before the gamma, so
 *    the window itself is captured to see it. It takes a second or two, says each check's result and
 *    exits with how many failed.
 */
#include <windows.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "video/video.h"

#define WIDTH       640
#define HEIGHT      480
#define XYZ         0x002u              /* the vertex format's position: x, y, z */
#define ALL         (VIDEO_CLEAR_COLOR | VIDEO_CLEAR_DEPTH | VIDEO_CLEAR_STENCIL)
#define BLACK       0xFF000000u
#define RED         0xFFC81E0Au
#define GREEN       0xFF14B428u
#define BLUE        0xFF3264DCu
#define GAME_GAMMA  0.88                /* vcScreenGamma */

static int s_failed;

static void result(int ok, const char *what)
{
    printf("%-6s %s\n", ok ? "ok" : "FAILED", what);
    s_failed += !ok;
}

/* Whether every pixel of the frame is `inside` in the rectangles and `outside` out of them. */
static void painted(const char *what, unsigned count, const VideoRect *rects, uint32_t inside, uint32_t outside)
{
    VideoImage image;
    unsigned x, y, k, wrong = 0, first_x = 0, first_y = 0;
    uint32_t first = 0;
    char text[256];

    if (!video_Screenshot(&image) || image.width != WIDTH || image.height != HEIGHT) {
        result(0, "the frame could not be read back");
        return;
    }
    for (y = 0; y < image.height; y++)
        for (x = 0; x < image.width; x++) {
            const uint8_t *p = image.pixels + (size_t)y * image.pitch + (size_t)x * 4;
            uint32_t found = 0xFF000000u | (uint32_t)p[0] << 16 | (uint32_t)p[1] << 8 | p[2], expected = outside;

            for (k = 0; k < count; k++)
                if ((int)x >= rects[k].x1 && (int)x < rects[k].x2 && (int)y >= rects[k].y1 && (int)y < rects[k].y2)
                    expected = inside;
            if (found != expected && !wrong++) {
                first_x = x;
                first_y = y;
                first = found;
            }
        }
    free(image.pixels);
    if (wrong)
        snprintf(text, sizeof text, "%s: %u pixels wrong, the first (%u, %u) is %08X", what, wrong, first_x,
                 first_y, first);
    result(!wrong, wrong ? text : what);
}

/* A rectangle of one colour over the whole viewport, at a depth. */
static void cover(float z, uint32_t color)
{
    struct { float x, y, z; uint32_t color; } v[4] = {
        { -1.0f, 1.0f, z, color }, { 1.0f, 1.0f, z, color }, { -1.0f, -1.0f, z, color }, { 1.0f, -1.0f, z, color },
    };

    video_SetVertexFormat(XYZ | VIDEO_FVF_DIFFUSE);
    video_Draw(VIDEO_TRIANGLE_STRIP, 2, v, sizeof v[0]);
}

static void depth_test(int on)
{
    video_SetRenderState(VIDEO_RS_ZENABLE, 1);
    video_SetRenderState(VIDEO_RS_ZWRITEENABLE, 0);
    video_SetRenderState(VIDEO_RS_ZFUNC, on ? VIDEO_CMP_LESSEQUAL : VIDEO_CMP_ALWAYS);
}

/* Draws only where the stencil is `value`; every pixel for a value below 0. */
static void stencil_test(int value)
{
    video_SetRenderState(VIDEO_RS_STENCILENABLE, value >= 0);
    video_SetRenderState(VIDEO_RS_STENCILFUNC, VIDEO_CMP_EQUAL);
    video_SetRenderState(VIDEO_RS_STENCILREF, value >= 0 ? (uint32_t)value : 0);
    video_SetRenderState(VIDEO_RS_STENCILMASK, 0xFF);
    video_SetRenderState(VIDEO_RS_STENCILWRITEMASK, 0);
}

static void state(void)
{
    static const float identity[16] = { 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 };

    video_SetTransform(VIDEO_WORLD, identity);
    video_SetTransform(VIDEO_VIEW, identity);
    video_SetTransform(VIDEO_PROJECTION, identity);
    video_SetRenderState(VIDEO_RS_LIGHTING, 0);
    video_SetRenderState(VIDEO_RS_CULLMODE, VIDEO_CULL_NONE);
    video_SetRenderState(VIDEO_RS_ALPHABLENDENABLE, 0);
    video_SetRenderState(VIDEO_RS_ALPHATESTENABLE, 0);
    video_SetRenderState(VIDEO_RS_FOGENABLE, 0);
    video_SetRenderState(VIDEO_RS_SPECULARENABLE, 0);
    video_SetRenderState(VIDEO_RS_COLORWRITEENABLE, 0xF);
    /* no stage: the vertex's colour as it is */
    video_SetStageState(0, VIDEO_TSS_COLOROP, VIDEO_TOP_DISABLE);
    video_SetStageState(0, VIDEO_TSS_ALPHAOP, VIDEO_TOP_DISABLE);
    depth_test(0);
    stencil_test(-1);
}

static void clears(void)
{
    static const VideoViewport whole = { 0, 0, WIDTH, HEIGHT, 0.0f, 1.0f };
    static const VideoViewport left = { 0, 0, WIDTH / 2, HEIGHT, 0.0f, 1.0f };
    static const VideoRect left_half = { 0, 0, WIDTH / 2, HEIGHT };
    static const VideoRect part = { 101, 53, 300, 211 };
    static const VideoRect two[2] = { { 0, 0, WIDTH, 240 }, { 17, 301, 18, 303 } };

    video_SetViewport(&whole);
    state();

    video_Clear(0, NULL, ALL, RED, 1.0f, 0);
    painted("a clear with no rectangles takes all of the target", 0, NULL, RED, RED);
    video_Clear(1, &part, VIDEO_CLEAR_COLOR, GREEN, 1.0f, 0);
    painted("a clear of a part leaves the rest of the colour", 1, &part, GREEN, RED);
    video_Clear(0, NULL, ALL, RED, 1.0f, 0);
    video_Clear(2, two, ALL, BLUE, 1.0f, 0);
    painted("two parts in one clear, one of them a pixel wide", 2, two, BLUE, RED);

    /* what is nearer than the depth of a part is drawn there, and the rest has its own */
    video_Clear(0, NULL, ALL, BLACK, 1.0f, 0);
    video_Clear(1, &part, VIDEO_CLEAR_DEPTH, RED, 0.25f, 0);
    painted("a clear of a part's depth leaves the colour", 0, NULL, BLACK, BLACK);
    depth_test(1);
    cover(0.5f, GREEN);
    painted("a part's depth nearer than what is drawn hides it there, and only there", 1, &part, BLACK, GREEN);
    video_Clear(0, NULL, ALL, BLACK, 0.25f, 0);
    video_Clear(1, &part, VIDEO_CLEAR_DEPTH, RED, 1.0f, 0);
    cover(0.5f, GREEN);
    painted("a part's depth at the farthest shows it there, and only there", 1, &part, GREEN, BLACK);
    depth_test(0);

    /* the stencil alone, and the depth alone */
    video_Clear(0, NULL, ALL, BLACK, 0.25f, 0);
    video_Clear(1, &part, VIDEO_CLEAR_STENCIL, RED, 1.0f, 5);
    stencil_test(5);
    cover(0.5f, GREEN);
    painted("a clear of a part's stencil is of that part", 1, &part, GREEN, BLACK);
    stencil_test(-1);
    video_Clear(0, NULL, VIDEO_CLEAR_COLOR, BLACK, 1.0f, 0);
    depth_test(1);
    cover(0.5f, GREEN);
    painted("and leaves its depth", 0, NULL, BLACK, BLACK);
    video_Clear(1, &part, VIDEO_CLEAR_DEPTH, RED, 1.0f, 0);
    depth_test(0);
    stencil_test(5);
    cover(0.5f, BLUE);
    painted("a clear of a part's depth leaves its stencil", 1, &part, BLUE, BLACK);
    stencil_test(-1);

    /* all three at once, the part's depth one the rest has not */
    video_Clear(0, NULL, ALL, BLACK, 0.25f, 0);
    video_Clear(1, &part, ALL, RED, 1.0f, 7);
    painted("the colour, the depth and the stencil of a part: the colour", 1, &part, RED, BLACK);
    depth_test(1);
    stencil_test(7);
    cover(0.5f, GREEN);
    painted("the colour, the depth and the stencil of a part: the other two", 1, &part, GREEN, BLACK);
    state();

    /* the clear leaves the viewport and the rest of the pipeline to the draws after it */
    video_Clear(0, NULL, ALL, RED, 1.0f, 0);
    video_SetViewport(&left);
    cover(0.5f, GREEN);
    video_Clear(1, &part, VIDEO_CLEAR_COLOR, BLUE, 1.0f, 0);
    cover(0.5f, GREEN);
    painted("a draw after it goes where it would have without it", 1, &left_half, GREEN, RED);
    video_SetViewport(&whole);
    cover(0.5f, BLUE);
    painted("and so does one after another viewport", 0, NULL, BLUE, BLUE);
}

/* ── Draws in a part of what is drawn to ───────────────────── */

/* How a rectangle is drawn: with its vertices on the screen already, which the bridge also hands on when
 * it runs a vertex program on the CPU, in order or through indices; or with a vertex program on the GPU. */
enum { ON_SCREEN, ON_SCREEN_INDEXED, PROGRAM, ROUTES };
static const char *const s_route[ROUTES] = { "on the screen", "on the screen, indexed", "a vertex program" };

/* A rectangle of one colour at `depth`, the one it has to leave. */
static void rectangle(int route, const VideoViewport *view, const VideoRect *r, float depth, uint32_t color)
{
    static const uint16_t corners[6] = { 0, 1, 2, 2, 1, 3 };
    const float x[4] = { (float)r->x1, (float)r->x2, (float)r->x1, (float)r->x2 };
    const float y[4] = { (float)r->y1, (float)r->y1, (float)r->y2, (float)r->y2 };
    int k;

    if (route == PROGRAM) {
        /* MOV oPos, v0; MOV oD0, v3, the last: what the program says is in clip space, which the viewport
         * takes to its part of the target and to its range of depths */
        static const uint32_t program[2][4] = { { 0, 0x0020001B, 0x0836106C, 0x2070F800 },
                                                { 0, 0x0020061B, 0x0836106C, 0x2070F819 } };
        static const VertexProgramInput inputs[2] = { { 0, 0x32, 0, 0 }, { 3, 0x40, 0, 12 } };
        static const float constants[192][4];
        struct { float x, y, z; uint32_t color; } v[4];
        int changed = 1, constants_changed = 1;
        VideoProgramDraw d;

        for (k = 0; k < 4; k++) {
            v[k].x = (x[k] - view->x) / view->width * 2.0f - 1.0f;
            v[k].y = 1.0f - (y[k] - view->y) / view->height * 2.0f;
            v[k].z = (depth - view->min_z) / (view->max_z - view->min_z);
            v[k].color = color;
        }
        memset(&d, 0, sizeof d);
        d.program = program;
        d.slots = 2;
        d.inputs = inputs;
        d.input_count = 2;
        d.declaration = inputs;
        d.changed = &changed;
        d.constants = constants;
        d.constant_count = 192;
        d.constants_changed = &constants_changed;
        d.stream[0] = (const uint8_t *)v;
        d.stride[0] = sizeof v[0];
        d.stream_bytes[0] = sizeof v;
        d.primitive = VIDEO_TRIANGLE_STRIP;
        d.count = 2;
        d.vertex_count = 4;
        for (k = 0; k < VIDEO_STAGES; k++) {
            d.texture_set[k] = 4;
            d.texture_size[k][0] = d.texture_size[k][1] = 1.0f;
        }
        if (video_ProgramDraw(&d) != VIDEO_PROGRAM_DRAWN)
            result(0, "the vertex program was not drawn");
    } else {
        struct { float x, y, z, rhw; uint32_t color; } v[4];

        for (k = 0; k < 4; k++) {
            v[k].x = x[k];
            v[k].y = y[k];
            v[k].z = depth;
            v[k].rhw = 1.0f;
            v[k].color = color;
        }
        video_SetVertexFormat(VIDEO_FVF_XYZRHW | VIDEO_FVF_DIFFUSE);
        if (route == ON_SCREEN)
            video_Draw(VIDEO_TRIANGLE_STRIP, 2, v, sizeof v[0]);
        else
            video_DrawIndexed(VIDEO_TRIANGLES, 4, 2, corners, v, sizeof v[0]);
    }
}

/* What is drawn to: the back buffer, or a texture with a depth buffer of its own, which is drawn on the
 * back buffer, a pixel for a pixel, to look at it. Everything that is not drawn on is red. */
#define TEXTURE_WIDTH   256
#define TEXTURE_HEIGHT  128
static VideoTexture *s_texture;
static VideoDepth *s_texture_depth;

static void start(int texture, const VideoViewport *view, float depth)
{
    static const VideoViewport whole = { 0, 0, WIDTH, HEIGHT, 0.0f, 1.0f };
    static const VideoViewport whole_texture = { 0, 0, TEXTURE_WIDTH, TEXTURE_HEIGHT, 0.0f, 1.0f };

    if (texture && !s_texture) {
        s_texture = video_TextureCreate(TEXTURE_WIDTH, TEXTURE_HEIGHT, 1, 0x06, 1);
        s_texture_depth = video_DepthCreate(TEXTURE_WIDTH, TEXTURE_HEIGHT);
    }
    if (!video_SetTarget(texture ? s_texture : NULL, texture ? s_texture_depth : NULL))
        result(0, "the texture cannot be drawn to");
    state();
    video_SetViewport(texture ? &whole_texture : &whole);
    video_Clear(0, NULL, ALL, RED, depth, 0);
    video_SetViewport(view);
}

static void look(int texture, const char *what, const VideoRect *r, uint32_t inside)
{
    static const VideoViewport whole = { 0, 0, WIDTH, HEIGHT, 0.0f, 1.0f };
    static const VideoRect nothing;

    if (texture) {
        static const struct { float x, y, z, rhw, u, v; } v[4] = {
            { 0.0f, 0.0f, 0.0f, 1.0f, 0.0f, 0.0f }, { TEXTURE_WIDTH, 0.0f, 0.0f, 1.0f, 1.0f, 0.0f },
            { 0.0f, TEXTURE_HEIGHT, 0.0f, 1.0f, 0.0f, 1.0f },
            { TEXTURE_WIDTH, TEXTURE_HEIGHT, 0.0f, 1.0f, 1.0f, 1.0f },
        };

        video_SetTarget(NULL, NULL);
        state();
        video_SetViewport(&whole);
        video_Clear(0, NULL, ALL, RED, 1.0f, 0);
        video_SetTexture(0, s_texture);
        video_SetStageState(0, VIDEO_TSS_COLOROP, VIDEO_TOP_SELECTARG1);
        video_SetStageState(0, VIDEO_TSS_COLORARG1, 2);         /* the texture */
        video_SetStageState(0, VIDEO_TSS_MAGFILTER, 1);         /* its nearest texel */
        video_SetStageState(0, VIDEO_TSS_MINFILTER, 1);
        video_SetStageState(0, VIDEO_TSS_MIPFILTER, 0);
        video_SetVertexFormat(VIDEO_FVF_XYZRHW | 0x100);
        video_Draw(VIDEO_TRIANGLE_STRIP, 2, v, sizeof v[0]);
        video_SetTexture(0, NULL);
    }
    painted(what, 1, r ? r : &nothing, inside, RED);
}

/* On the console a viewport is also what is drawn on, whatever the vertices (SetViewport sets the window's
 * clip to it: 0x00156200, 0x00156940), and its range of depths is only for the fixed pipeline's own: the
 * ones on the screen have their depth, and a program's come out with theirs (D3D_CommonSetViewport,
 * 0x001586A0). */
static void viewports(int texture)
{
    static const VideoViewport views[2] = { { 100, 60, 320, 200, 0.25f, 0.75f }, { 16, 32, 128, 64, 0.25f, 0.75f } };
    static const VideoRect inner[2] = { { 150, 100, 250, 181 }, { 21, 40, 60, 81 } };
    static const VideoRect outer[2] = { { 20, 20, 600, 470 }, { 0, 0, TEXTURE_WIDTH, TEXTURE_HEIGHT } };
    const VideoViewport *view = &views[texture];
    const VideoRect all = { (int32_t)view->x, (int32_t)view->y, (int32_t)(view->x + view->width),
                            (int32_t)(view->y + view->height) };
    const char *where = texture ? "in a texture" : "in the back buffer";
    char what[256];
    int route;

    for (route = 0; route < ROUTES; route++) {
        start(texture, view, 1.0f);
        rectangle(route, view, &inner[texture], 0.5f, GREEN);
        snprintf(what, sizeof what, "%s, %s: goes where its vertices say", s_route[route], where);
        look(texture, what, &inner[texture], GREEN);

        start(texture, view, 1.0f);
        rectangle(route, view, &outer[texture], 0.5f, GREEN);
        snprintf(what, sizeof what, "%s, %s: is cut to the viewport", s_route[route], where);
        look(texture, what, &all, GREEN);

        /* 0.45 is nearer than 0.46; through the viewport's range again, 0.475 would not be */
        start(texture, view, 0.46f);
        depth_test(1);
        rectangle(route, view, &inner[texture], 0.45f, GREEN);
        snprintf(what, sizeof what, "%s, %s: is seen at its own depth", s_route[route], where);
        look(texture, what, &inner[texture], GREEN);

        /* and 0.74 is not nearer than 0.7, though 0.62 would be */
        start(texture, view, 0.7f);
        depth_test(1);
        rectangle(route, view, &inner[texture], 0.74f, GREEN);
        snprintf(what, sizeof what, "%s, %s: is hidden at its own depth", s_route[route], where);
        look(texture, what, NULL, GREEN);

        /* an ordinary draw after it: 0.4 of the viewport's range is 0.45, and 0.44 of it 0.47 */
        start(texture, view, 0.46f);
        rectangle(route, view, &inner[texture], 0.5f, BLUE);
        depth_test(1);
        cover(0.4f, GREEN);
        snprintf(what, sizeof what, "%s, %s: the draw after it has the viewport and its depths", s_route[route],
                 where);
        look(texture, what, &all, GREEN);

        start(texture, view, 0.46f);
        depth_test(1);
        rectangle(route, view, &inner[texture], 0.9f, BLUE);
        cover(0.44f, GREEN);
        snprintf(what, sizeof what, "%s, %s: and is hidden by them", s_route[route], where);
        look(texture, what, NULL, GREEN);
    }
    if (texture) {
        video_SetTarget(NULL, NULL);
        video_TextureRelease(s_texture);
        video_DepthRelease(s_texture_depth);
    }
}

/* The window's picture, a word a pixel (0x00RRGGBB) from the top; NULL when it cannot be taken. */
static uint32_t *window_picture(void)
{
    HWND window = FindWindowA("RobotechD3D11", NULL);
    BITMAPINFO info;
    RECT r;
    HDC screen, memory;
    HBITMAP bitmap;
    void *bits = NULL;
    uint32_t *picture = NULL;

    if (!window || !GetClientRect(window, &r) || r.right != WIDTH || r.bottom != HEIGHT)
        return NULL;
    memset(&info, 0, sizeof info);
    info.bmiHeader.biSize = sizeof info.bmiHeader;
    info.bmiHeader.biWidth = WIDTH;
    info.bmiHeader.biHeight = -HEIGHT;
    info.bmiHeader.biPlanes = 1;
    info.bmiHeader.biBitCount = 32;
    screen = GetDC(NULL);
    memory = CreateCompatibleDC(screen);
    bitmap = CreateDIBSection(screen, &info, DIB_RGB_COLORS, &bits, NULL, 0);
    SelectObject(memory, bitmap);
    if (PrintWindow(window, memory, PW_CLIENTONLY | 0x2 /* PW_RENDERFULLCONTENT */)) {
        GdiFlush();
        picture = (uint32_t *)malloc((size_t)WIDTH * HEIGHT * 4);
        if (picture)
            memcpy(picture, bits, (size_t)WIDTH * HEIGHT * 4);
    }
    DeleteDC(memory);
    DeleteObject(bitmap);
    ReleaseDC(NULL, screen);
    return picture;
}

/* Shows a frame of 64 grey bars, each its own level, and checks the frame and the window: the frame as it
 * was drawn, the window with each level as `ramp` has it. */
static void bars(const char *name, const uint8_t ramp[768])
{
    VideoImage image;
    uint32_t *picture;
    char text[256];
    int k, frame_wrong = 0, window_wrong = 0, level, shown = -1, expected = -1;

    video_SetGamma(ramp);
    for (k = 0; k < 4; k++) {
        int n;

        video_Clear(0, NULL, ALL, BLACK, 1.0f, 0);
        for (n = 0; n < 64; n++) {
            VideoRect bar = { n * 10, 0, n * 10 + 10, HEIGHT };

            level = n * 255 / 63;
            video_Clear(1, &bar, VIDEO_CLEAR_COLOR, 0xFF000000u | (uint32_t)level * 0x010101u, 1.0f, 0);
        }
        video_Present(0);
    }
    Sleep(250);
    if (video_Screenshot(&image)) {
        for (k = 0; k < WIDTH * HEIGHT; k++) {
            const uint8_t *p = image.pixels + (size_t)(k / WIDTH) * image.pitch + (size_t)(k % WIDTH) * 4;

            level = k % WIDTH / 10 * 255 / 63;
            frame_wrong += p[0] != level || p[1] != level || p[2] != level;
        }
        free(image.pixels);
    } else {
        frame_wrong = -1;
    }
    snprintf(text, sizeof text, "%s: the frame stays as it was drawn (%d pixels are not)", name, frame_wrong);
    result(!frame_wrong, text);
    picture = window_picture();
    if (!picture) {
        snprintf(text, sizeof text, "%s: the window's picture could not be taken", name);
        result(0, text);
        return;
    }
    /* not the first row, where Windows draws the line under the title bar */
    for (k = WIDTH; k < WIDTH * HEIGHT; k++) {
        uint32_t found = picture[k] & 0xFFFFFFu, want;

        level = k % WIDTH / 10 * 255 / 63;
        want = (uint32_t)ramp[level] << 16 | (uint32_t)ramp[256 + level] << 8 | ramp[512 + level];
        if (found != want && !window_wrong++) {
            shown = (int)found;
            expected = (int)want;
        }
    }
    free(picture);
    if (window_wrong)
        snprintf(text, sizeof text, "%s: %d pixels of the window are wrong, the first %06X and not %06X", name,
                 window_wrong, (unsigned)shown, (unsigned)expected);
    else
        snprintf(text, sizeof text, "%s: the window shows each level as the ramp has it", name);
    result(!window_wrong, text);
}

static void gamma(void)
{
    uint8_t identity[768], game[768], apart[768];
    int i, v;

    for (i = 0; i < 256; i++) {
        identity[i] = identity[256 + i] = identity[512 + i] = (uint8_t)i;
        /* vcScreenSetGamma's: 255 x (i / 255) to the power 1 / gamma, cut to an integer */
        v = (int)(255.0 * pow(i / 255.0, 1.0 / GAME_GAMMA));
        game[i] = game[256 + i] = game[512 + i] = (uint8_t)(v > 255 ? 255 : v);
        /* a ramp a colour, to tell them apart */
        apart[i] = (uint8_t)(i / 2);
        apart[256 + i] = (uint8_t)i;
        apart[512 + i] = (uint8_t)(255 - i);
    }
    bars("no gamma", identity);
    bars("the game's gamma (0.88)", game);
    bars("a ramp for each colour", apart);
    bars("no gamma again", identity);
}

int main(void)
{
    VideoMode mode;

    _putenv("ROBOTECH_WINDOW_SCALE=1");
    memset(&mode, 0, sizeof mode);
    mode.width = WIDTH;
    mode.height = HEIGHT;
    mode.color_format = 0x07;           /* as the game asks for it (src/game/engine/screen.c) */
    mode.back_buffers = 2;
    mode.multisample = 0x1121;
    mode.swap_effect = 1;
    mode.depth = 1;
    mode.depth_format = 0x2A;
    mode.interval = 1;
    if (!video_Open(&mode)) {
        printf("FAILED no window or device\n");
        return 1;
    }
    clears();
    viewports(0);
    viewports(1);
    gamma();
    printf("%d failed\n", s_failed);
    return s_failed;
}
