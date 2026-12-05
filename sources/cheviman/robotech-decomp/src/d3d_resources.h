/**
 *    Name:        d3d_resources.h
 *    Description: the Direct3D resources the game holds, kept in its memory as the XDK lays them out
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    The game reads what Direct3D hands it: a texture's or a vertex buffer's Data, a texture's Format and
 *    Size, the pointer a lock returns, and it counts references on them. So the port makes those objects
 *    in the game's memory with the XDK's layout (d3d_resources.c says which fields), and counts on them as
 *    the XDK does. Every address here is the game's (a guest address); 0 is none.
 */
#ifndef D3D_RESOURCES_H
#define D3D_RESOURCES_H

#include <stdint.h>

/* The fields every resource starts with, and a pixel container's after them. */
#define D3DRES_COMMON           0x00u
#define D3DRES_DATA             0x04u       /* a physical address: the texels, the vertices */
#define D3DRES_LOCK             0x08u
#define D3DRES_FORMAT           0x0Cu
#define D3DRES_SIZE             0x10u
#define D3DRES_PARENT           0x14u       /* a surface's texture; 0 for the device's own */

/* The resource's kind, in Common. */
#define D3DRES_TYPE_MASK        0x00070000u
#define D3DRES_TYPE_VERTEXBUFFER 0x00000000u
#define D3DRES_TYPE_TEXTURE     0x00040000u
#define D3DRES_TYPE_SURFACE     0x00050000u

/* Memory of the game's for an object of the port's making: zeroed, and given back with its size. */
uint32_t d3dres_Alloc(uint32_t bytes);
void d3dres_Free(uint32_t va, uint32_t bytes);

/* The Format and Size words of a pixel container, and the bytes its texels take (every level).
 * `pitch` 0 lets a linear format's rows be as long as they need, rounded to 64 bytes. */
uint32_t d3dres_Encode(uint32_t width, uint32_t height, uint32_t depth, uint32_t levels, uint32_t format,
                       uint32_t pitch, int cube, int volume, uint32_t *format_word, uint32_t *size_word);

/* The sides of a pixel container, in texels, from its words. */
void d3dres_Extent(uint32_t format_word, uint32_t size_word, uint32_t *width, uint32_t *height);

/* A level of a texture: where its texels are (an address the game can write through), the bytes a row
 * takes, and the words a surface of it has. */
typedef struct {
    uint32_t bits;
    uint32_t pitch;
    uint32_t format_word, size_word;
    uint32_t texel_bits;
} D3DResLevel;

void d3dres_Level(uint32_t texture, uint32_t level, D3DResLevel *out);

/* The objects the entries hand the game; 0 when the memory cannot be had. */
uint32_t d3dres_CreateTexture(uint32_t width, uint32_t height, uint32_t depth, uint32_t levels, uint32_t usage,
                              uint32_t format, uint32_t type);
uint32_t d3dres_CreateVertexBuffer(uint32_t length);
uint32_t d3dres_CreateLevelSurface(uint32_t texture, uint32_t level);
/* A surface of the device's own: no texture behind it, and no texels the game can reach. */
uint32_t d3dres_CreateDeviceSurface(uint32_t width, uint32_t height, uint32_t format);

/* The game's references: what D3DResource_AddRef and D3DResource_Release return. */
uint32_t d3dres_AddRef(uint32_t resource);
uint32_t d3dres_Release(uint32_t resource);
/* The device's own, while a resource is set in it (a stage's texture, a stream, the indices). */
void d3dres_Hold(uint32_t resource);
void d3dres_Drop(uint32_t resource);
/* The same for the surfaces drawn to, which hold their texture with them. */
void d3dres_HoldSurface(uint32_t surface);
void d3dres_DropSurface(uint32_t surface);

/* Called with a resource's address as it is destroyed, before its memory is given back. */
void d3dres_OnDestroy(void (*destroyed)(uint32_t resource));

#endif
