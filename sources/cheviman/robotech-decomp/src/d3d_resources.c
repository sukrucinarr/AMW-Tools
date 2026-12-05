/**
 *    Name:        d3d_resources.c
 *    Description: the Direct3D resources the game holds, kept in its memory as the XDK lays them out
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    What the XDK's Direct3D 8 leaves in the game's memory for each resource, made by the port (the XDK's
 *    code is replaced, docs/d3d.md):
 *
 *      a texture         0x14 bytes: Common, Data, Lock, Format, Size
 *      a vertex buffer   0x0C bytes: Common, Data, Lock
 *      a surface         0x18 bytes: a texture's five fields and Parent, the texture it is a level of
 *
 *    Common counts the references: the low 16 bits the game's (D3DResource_AddRef and Release), four bits
 *    at 0x00780000 the device's own, one for each place the resource is set in it (0x00080000 each), and
 *    the resource lives while either is not zero. Bits 16 to 18 are its kind and 0x01000000 says Direct3D
 *    made it, which here tells the port's objects from the headers the game builds itself: only the
 *    first are given back to the port's allocator.
 *
 *    Data is the physical address of the texels or the vertices, which the game reaches through the
 *    console's window on physical memory (0x80000000 | Data): the memory is taken from the runtime's
 *    contiguous arena, where the kernel's MmAllocateContiguousMemoryEx takes the XDK's. The objects
 *    themselves were the XDK's LocalAlloc's; here they come from the runtime's heap, kept in lists by
 *    size once given back, since that heap does not take memory back.
 *
 *    Format packs the format code, the levels and log2 of each side; a format whose sides need not be
 *    powers of two (the linear ones) has its sides and its pitch in Size instead. A texture's levels
 *    follow one another with no padding, each side halved down to one texel (to one block of four for
 *    the formats in blocks).
 */
#include <stdio.h>
#include <string.h>

#include <xbox/xboxrecomp.h>

#include "d3d_resources.h"

extern ptrdiff_t g_xbox_mem_offset;

#define COMMON_REFCOUNT     0x0000FFFFu
#define COMMON_INTERNAL     0x00780000u
#define COMMON_INTERNAL_ONE 0x00080000u
#define COMMON_D3DCREATED   0x01000000u
#define COMMON_ALIVE        (COMMON_REFCOUNT | COMMON_INTERNAL)

#define PHYSICAL_WINDOW     0x80000000u     /* where physical memory shows to the game */
#define PHYSICAL_MASK       0x0FFFFFFFu
#define PHYSICAL_TOP        0x07FFFFFFu     /* the 128 MB the XDK asks its memory below */

#define TEXTURE_BYTES       0x14u
#define BUFFER_BYTES        0x0Cu
#define SURFACE_BYTES       0x18u
#define TEXTURE_ALIGNMENT   0x80u

#define USAGE_BORDERSOURCE_TEXTURE 0x00010000u
#define FORMAT_BORDERSOURCE_COLOR  0x00000008u
#define RTYPE_VOLUMETEXTURE 4u
#define RTYPE_CUBETEXTURE   5u

/* The console's formats: the bits a texel takes in bits 2 to 5, and bit 0 set where the sides are powers
 * of two and kept as their logarithms (the swizzled formats). Indexed by D3DFORMAT. */
static const uint8_t s_formats[0x42] = {
    0x09, 0x09, 0x11, 0x91, 0x11, 0x91, 0xA1, 0xA1, 0x00, 0x00, 0x00, 0x09, 0x04, 0x00, 0x08, 0x08,
    0x12, 0x92, 0xA2, 0x8A, 0x00, 0x00, 0x12, 0x92, 0x00, 0x09, 0x11, 0x0A, 0x92, 0x12, 0xA2, 0x0A,
    0x12, 0x00, 0x00, 0x00, 0x10, 0x10, 0x00, 0x11, 0x11, 0x11, 0x61, 0x61, 0x51, 0x51, 0x62, 0x62,
    0x52, 0x52, 0x11, 0x21, 0x00, 0x12, 0x00, 0x12, 0x11, 0x11, 0x21, 0x21, 0x21, 0x12, 0x12, 0x22,
    0x22, 0x22,
};

#define FORMAT_DXT1         0x0Cu
#define FORMAT_DXT3         0x0Eu
#define FORMAT_DXT5         0x0Fu

static void (*s_destroyed)(uint32_t resource);

static uint32_t get32(uint32_t va)
{
    return *(const volatile uint32_t *)((uintptr_t)va + g_xbox_mem_offset);
}

static void put32(uint32_t va, uint32_t value)
{
    *(volatile uint32_t *)((uintptr_t)va + g_xbox_mem_offset) = value;
}

/* ── Memory ────────────────────────────────────────────────── */

#define FREE_CLASSES    6
#define FREE_KEPT       512

static struct {
    uint32_t bytes;
    uint32_t va[FREE_KEPT];
    unsigned count;
} s_free[FREE_CLASSES];

uint32_t d3dres_Alloc(uint32_t bytes)
{
    uint32_t va = 0;
    int i;

    for (i = 0; i < FREE_CLASSES; i++)
        if (s_free[i].bytes == bytes && s_free[i].count) {
            va = s_free[i].va[--s_free[i].count];
            break;
        }
    if (!va)
        va = xbox_HeapAlloc(bytes, 16);
    if (va)
        memset((void *)((uintptr_t)va + g_xbox_mem_offset), 0, bytes);
    return va;
}

void d3dres_Free(uint32_t va, uint32_t bytes)
{
    int i;

    if (!va)
        return;
    for (i = 0; i < FREE_CLASSES; i++) {
        if (!s_free[i].bytes)
            s_free[i].bytes = bytes;
        if (s_free[i].bytes == bytes) {
            if (s_free[i].count < FREE_KEPT)
                s_free[i].va[s_free[i].count++] = va;
            return;
        }
    }
}

/* ── Formats ───────────────────────────────────────────────── */

static uint32_t texel_bits(uint32_t format)
{
    return format < sizeof s_formats ? s_formats[format] & 0x3Cu : 0;
}

static int in_blocks(uint32_t format)
{
    return format == FORMAT_DXT1 || format == FORMAT_DXT3 || format == FORMAT_DXT5;
}

/* Sides kept as logarithms: the swizzled formats and the ones in blocks. */
static int by_logarithm(uint32_t format)
{
    return in_blocks(format) || (format < sizeof s_formats && (s_formats[format] & 1u));
}

/* The lowest bit set, as the XDK takes the logarithm of a side. */
static uint32_t log2_of(uint32_t side)
{
    uint32_t n = 0;

    if (!side)
        return 0;
    while (!(side & 1u)) {
        side >>= 1;
        n++;
    }
    return n;
}

static uint32_t larger(uint32_t a, uint32_t b)
{
    return a > b ? a : b;
}

/* The bytes of the levels before `level`, and of all of them for `level` the count: each level a texel
 * (or a block's share) for every position, the sides halved from one to the next. */
static uint32_t bytes_before(uint32_t format, uint32_t w, uint32_t h, uint32_t d, uint32_t level)
{
    uint32_t least = in_blocks(format) ? 2u : 0u, bytes = 0;

    while (level--) {
        bytes += ((1u << (larger(w, least) + larger(h, least) + d)) * texel_bits(format)) >> 3;
        if (w) w--;
        if (h) h--;
        if (d) d--;
    }
    return bytes;
}

uint32_t d3dres_Encode(uint32_t width, uint32_t height, uint32_t depth, uint32_t levels, uint32_t format,
                       uint32_t pitch, int cube, int volume, uint32_t *format_word, uint32_t *size_word)
{
    uint32_t w = 0, h = 0, d = 0, bytes, linear_width = 0;

    if (by_logarithm(format)) {
        w = log2_of(width);
        h = log2_of(height);
        d = log2_of(depth);
        if (!levels)
            levels = larger(larger(w, h), d) + 1;
        bytes = bytes_before(format, w, h, d, levels);
        if (cube)
            bytes = ((bytes + 0x7Fu) & ~0x7Fu) * 6u;
    } else {
        if (!levels)
            levels = 1;
        if (!pitch)
            pitch = (((texel_bits(format) * width) >> 3) + 0x3Fu) & ~0x3Fu;
        bytes = height * pitch;
        linear_width = width;
    }
    *format_word = (d << 28) | (h << 24) | (w << 20) | (levels << 16) | (format << 8)
                 | ((volume ? 3u : 2u) << 4) | (cube ? 4u : 0u) | 9u;
    *size_word = linear_width ? (((pitch >> 6) - 1u) << 24) | ((height - 1u) << 12) | (width - 1u) : 0;
    return bytes;
}

void d3dres_Extent(uint32_t format_word, uint32_t size_word, uint32_t *width, uint32_t *height)
{
    if (size_word) {
        *width = (size_word & 0xFFFu) + 1u;
        *height = ((size_word >> 12) & 0xFFFu) + 1u;
    } else {
        *width = 1u << ((format_word >> 20) & 0xFu);
        *height = 1u << ((format_word >> 24) & 0xFu);
    }
}

void d3dres_Level(uint32_t texture, uint32_t level, D3DResLevel *out)
{
    uint32_t fw = get32(texture + D3DRES_FORMAT), sw = get32(texture + D3DRES_SIZE);
    uint32_t format = (fw >> 8) & 0xFFu, bits = texel_bits(format);
    uint32_t w = (fw >> 20) & 0xFu, h = (fw >> 24) & 0xFu, d = fw >> 28, n;

    out->bits = get32(texture + D3DRES_DATA) | PHYSICAL_WINDOW;
    out->texel_bits = bits;
    out->size_word = sw;
    if (sw) {
        /* a linear one has the one level */
        out->format_word = fw;
        out->pitch = ((sw >> 24) + 1u) << 6;
        return;
    }
    out->bits += bytes_before(format, w, h, d, level);
    for (n = level; n; n--) {
        if (w) w--;
        if (h) h--;
        if (d) d--;
    }
    /* the level's own sides, the rest of the word the texture's */
    out->format_word = (d << 28) | (h << 24) | (w << 20) | (fw & 0x000FFFFFu);
    if (in_blocks(format))
        w = larger(w, 2u);
    if (format == FORMAT_DXT1)
        out->pitch = (1u << w) << 1;
    else if (in_blocks(format))
        out->pitch = (1u << w) << 2;
    else
        out->pitch = ((1u << w) * bits) >> 3;
}

/* ── The objects ───────────────────────────────────────────── */

/* Contiguous memory, as the XDK takes it from the kernel: Data is what is left of the address without
 * the window's bits. */
static int contiguous(uint32_t bytes, uint32_t alignment, uint32_t *data)
{
    uint32_t va = xbox_ContiguousAllocEx(bytes, alignment, 0, PHYSICAL_TOP);

    *data = va & PHYSICAL_MASK;
    return va != 0;
}

uint32_t d3dres_CreateTexture(uint32_t width, uint32_t height, uint32_t depth, uint32_t levels, uint32_t usage,
                              uint32_t format, uint32_t type)
{
    uint32_t fw, sw, data, texture;
    uint32_t bytes = d3dres_Encode(width, height, depth, levels, format, 0, type == RTYPE_CUBETEXTURE,
                                   type == RTYPE_VOLUMETEXTURE, &fw, &sw);

    if (usage & USAGE_BORDERSOURCE_TEXTURE)
        fw &= ~FORMAT_BORDERSOURCE_COLOR;
    texture = d3dres_Alloc(TEXTURE_BYTES);
    if (!texture)
        return 0;
    if (!contiguous(bytes, TEXTURE_ALIGNMENT, &data)) {
        d3dres_Free(texture, TEXTURE_BYTES);
        return 0;
    }
    put32(texture + D3DRES_COMMON, COMMON_D3DCREATED | D3DRES_TYPE_TEXTURE | 1u);
    put32(texture + D3DRES_DATA, data);
    put32(texture + D3DRES_LOCK, 0);
    put32(texture + D3DRES_FORMAT, fw);
    put32(texture + D3DRES_SIZE, sw);
    return texture;
}

uint32_t d3dres_CreateVertexBuffer(uint32_t length)
{
    uint32_t data, buffer = d3dres_Alloc(BUFFER_BYTES);

    if (!buffer)
        return 0;
    if (!contiguous(length, 0, &data)) {
        d3dres_Free(buffer, BUFFER_BYTES);
        return 0;
    }
    put32(buffer + D3DRES_COMMON, COMMON_D3DCREATED | D3DRES_TYPE_VERTEXBUFFER | 1u);
    put32(buffer + D3DRES_DATA, data);
    return buffer;
}

static uint32_t new_surface(uint32_t format_word, uint32_t size_word, uint32_t data, uint32_t parent)
{
    uint32_t surface = d3dres_Alloc(SURFACE_BYTES);

    if (!surface)
        return 0;
    put32(surface + D3DRES_COMMON, COMMON_D3DCREATED | D3DRES_TYPE_SURFACE | 1u);
    put32(surface + D3DRES_DATA, data & PHYSICAL_MASK);
    put32(surface + D3DRES_LOCK, 0);
    put32(surface + D3DRES_FORMAT, format_word);
    put32(surface + D3DRES_SIZE, size_word);
    put32(surface + D3DRES_PARENT, parent);
    return surface;
}

uint32_t d3dres_CreateLevelSurface(uint32_t texture, uint32_t level)
{
    D3DResLevel at;
    uint32_t surface;

    d3dres_Level(texture, level, &at);
    surface = new_surface(at.format_word, at.size_word, at.bits, texture);
    if (surface)
        d3dres_AddRef(texture);
    return surface;
}

/* The device's surfaces have linear formats: X8R8G8B8 becomes its linear twin, as the depth formats do. */
uint32_t d3dres_CreateDeviceSurface(uint32_t width, uint32_t height, uint32_t format)
{
    uint32_t fw, sw;

    d3dres_Encode(width, height, 1, 1, format, 0, 0, 0, &fw, &sw);
    return new_surface(fw, sw, 0, 0);
}

/* ── References ────────────────────────────────────────────── */

void d3dres_OnDestroy(void (*destroyed)(uint32_t resource))
{
    s_destroyed = destroyed;
}

static void destroy(uint32_t resource)
{
    uint32_t common = get32(resource + D3DRES_COMMON), type = common & D3DRES_TYPE_MASK;

    if (s_destroyed)
        s_destroyed(resource);
    if (!(common & COMMON_D3DCREATED)
            || (type != D3DRES_TYPE_VERTEXBUFFER && type != D3DRES_TYPE_TEXTURE && type != D3DRES_TYPE_SURFACE)) {
        /* a header of the game's own making (its index data, say), not one of the three kinds the
         * port makes: the XDK would hand it to LocalFree, which is not the port's to answer for
         * memory it never gave */
        static int told;

        if (!told++)
            fprintf(stderr, "[D3D] resource 0x%08X (Common 0x%08X) released to nothing: not made by Direct3D\n",
                    resource, common);
        return;
    }
    if (type == D3DRES_TYPE_SURFACE) {
        /* its texels are its texture's, or nobody's */
        d3dres_Free(resource, SURFACE_BYTES);
        return;
    }
    xbox_ContiguousFree(get32(resource + D3DRES_DATA) | PHYSICAL_WINDOW);
    d3dres_Free(resource, type == D3DRES_TYPE_TEXTURE ? TEXTURE_BYTES : BUFFER_BYTES);
}

static uint32_t surface_parent(uint32_t resource, uint32_t common)
{
    return (common & D3DRES_TYPE_MASK) == D3DRES_TYPE_SURFACE ? get32(resource + D3DRES_PARENT) : 0;
}

/* A surface nobody holds takes a reference on its texture as it is taken again. */
uint32_t d3dres_AddRef(uint32_t resource)
{
    uint32_t common = get32(resource + D3DRES_COMMON), parent;

    if (!(common & COMMON_REFCOUNT) && (parent = surface_parent(resource, common)) != 0)
        d3dres_AddRef(parent);
    common = get32(resource + D3DRES_COMMON) + 1u;
    put32(resource + D3DRES_COMMON, common);
    return common & COMMON_REFCOUNT;
}

uint32_t d3dres_Release(uint32_t resource)
{
    uint32_t common = get32(resource + D3DRES_COMMON), parent;

    if ((common & COMMON_REFCOUNT) == 1u) {
        if ((parent = surface_parent(resource, common)) != 0)
            d3dres_Release(parent);
        common = get32(resource + D3DRES_COMMON);
        if (!(common & COMMON_INTERNAL)) {
            destroy(resource);
            return 0;
        }
    }
    common--;
    put32(resource + D3DRES_COMMON, common);
    return common & COMMON_REFCOUNT;
}

void d3dres_Hold(uint32_t resource)
{
    if (resource)
        put32(resource + D3DRES_COMMON, get32(resource + D3DRES_COMMON) + COMMON_INTERNAL_ONE);
}

void d3dres_Drop(uint32_t resource)
{
    uint32_t common;

    if (!resource)
        return;
    common = get32(resource + D3DRES_COMMON) - COMMON_INTERNAL_ONE;
    put32(resource + D3DRES_COMMON, common);
    if (!(common & COMMON_ALIVE))
        destroy(resource);
}

/* The first hold on a level's surface holds its texture too, and the last lets it go. */
void d3dres_HoldSurface(uint32_t surface)
{
    uint32_t common, parent;

    if (!surface)
        return;
    common = get32(surface + D3DRES_COMMON);
    if (!(common & COMMON_INTERNAL) && (parent = surface_parent(surface, common)) != 0)
        put32(parent + D3DRES_COMMON, get32(parent + D3DRES_COMMON) + COMMON_INTERNAL_ONE);
    put32(surface + D3DRES_COMMON, get32(surface + D3DRES_COMMON) + COMMON_INTERNAL_ONE);
}

void d3dres_DropSurface(uint32_t surface)
{
    uint32_t common, parent;

    if (!surface)
        return;
    common = get32(surface + D3DRES_COMMON);
    if ((common & COMMON_INTERNAL) != COMMON_INTERNAL_ONE) {
        put32(surface + D3DRES_COMMON, common - COMMON_INTERNAL_ONE);
        return;
    }
    if ((parent = surface_parent(surface, common)) != 0)
        d3dres_Drop(parent);
    common = get32(surface + D3DRES_COMMON);
    if (!(common & COMMON_REFCOUNT)) {
        destroy(surface);
        return;
    }
    put32(surface + D3DRES_COMMON, common - COMMON_INTERNAL_ONE);
}
