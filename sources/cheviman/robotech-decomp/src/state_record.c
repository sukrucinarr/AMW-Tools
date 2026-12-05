/**
 *    Name:        state_record.c
 *    Description: records every picture's hash and the game's state at each one, for two runs to be
 *                 compared whole (tools/record_frames.py, tools/record_state.py)
 *    Version:     0.2.0
 *    Created:     30-11-2026
 *    Modified:    01-12-2026
 *    Author:      Sebastian Toyos
 *
 *    ROBOTECH_RECORD_PICTURES=<file>: each picture presented, with the MD5 of the BMP that
 *    ROBOTECH_D3D11_DUMP would write of it: the frame before the gamma. The bridge makes those bytes once,
 *    and what is written and what is hashed are the same ones. A line each:
 *
 *        robotech pictures 1
 *        00000 <MD5, 32 digits>
 *        ...
 *        end <how many> <MD5 of all the lines before this one>
 *
 *    "none" in an MD5's place is a picture that could not be read back.
 *
 *    ROBOTECH_RECORD_STATE=<file>: the game's state as each picture is about to be presented, what
 *    state_layout.h lists. When it is read: the game has called D3DDevice_Swap, after the frame's ticks
 *    (none to four, 33 ms each), the callback after them and all the drawing, and before anything else of
 *    the game runs. So a picture's record is the state it was drawn from, and what the drawing itself
 *    changed: the cosmetic random numbers, and some of the game's own state too (the HUD's missile
 *    warning, IncomingMissileElement_Draw, clears an entity's slots of missiles that are gone). A tick
 *    that is not a frame's last has no record, and what runs once the picture is presented goes with
 *    the next one (MissionEndTimerUpdate as a mission ends, the ticks that skip a cinema).
 *    ROBOTECH_WATCH is read after the frame's number goes up: its frame N + 1 is picture N here, with
 *    nothing of the game's run between the two.
 *
 *    The game is one thread, the one that presents, so nothing changes while it is read; nothing is ever
 *    written to its memory, and no address is read that is not in the console's 64 MB past its first
 *    64 KB. A list that does not add up (an address outside, an index out of its pool, a ring that goes
 *    round early or does not close) is an error in the picture's record, which fails the whole recording
 *    when it is read; the rest of that picture is still recorded.
 *
 *    The session, one of the three numbers each picture has, starts at 0 and goes up by one each time
 *    vcGameTime is less than it was in the picture before: the game sets it back to 0 as it lets go of
 *    all its objects.
 *
 *    The file, with its numbers in little-endian and varints of 7 bits a byte, the lowest first:
 *
 *        "RBSTATE1", u32 and the rows of state_layout.h as text, a line each
 *        for each picture: 'P', u32 the length of what follows, and
 *            u32 picture, u32 session, u32 vcGameTime
 *            varint errors, each a varint and that many characters
 *            varint 0: the same records as the picture before, in the same order; or 1, varint how many
 *                and each one's varint section and u32 key
 *            varint how many of the words changed, varint for each how many did not since the one
 *                before, and u32 each one's value
 *        'E', u32 how many pictures, and the MD5 (16 bytes) of everything up to there
 *
 *    The words are all the records' one after another. A word is compared with the same word of the
 *    picture before's record of the same section and key, or with 0 when it had none. Sections are
 *    numbered from 0: the variables (one record, key 0), the Census, and each TABLE and OBJECTS row in
 *    order. The same states always give the same bytes.
 *
 *    Without the settings nothing is read and nothing is done.
 */
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "state_record.h"

extern ptrdiff_t g_xbox_mem_offset;

/* ── MD5 (RFC 1321) ────────────────────────────────────────── */

typedef struct {
    uint32_t a, b, c, d;
    uint64_t size;                      /* the bytes so far */
    uint8_t block[64];                  /* the ones of the block not yet full */
} Md5;

static const uint32_t s_md5_sines[64] = {
    0xD76AA478, 0xE8C7B756, 0x242070DB, 0xC1BDCEEE, 0xF57C0FAF, 0x4787C62A, 0xA8304613, 0xFD469501,
    0x698098D8, 0x8B44F7AF, 0xFFFF5BB1, 0x895CD7BE, 0x6B901122, 0xFD987193, 0xA679438E, 0x49B40821,
    0xF61E2562, 0xC040B340, 0x265E5A51, 0xE9B6C7AA, 0xD62F105D, 0x02441453, 0xD8A1E681, 0xE7D3FBC8,
    0x21E1CDE6, 0xC33707D6, 0xF4D50D87, 0x455A14ED, 0xA9E3E905, 0xFCEFA3F8, 0x676F02D9, 0x8D2A4C8A,
    0xFFFA3942, 0x8771F681, 0x6D9D6122, 0xFDE5380C, 0xA4BEEA44, 0x4BDECFA9, 0xF6BB4B60, 0xBEBFBC70,
    0x289B7EC6, 0xEAA127FA, 0xD4EF3085, 0x04881D05, 0xD9D4D039, 0xE6DB99E5, 0x1FA27CF8, 0xC4AC5665,
    0xF4292244, 0x432AFF97, 0xAB9423A7, 0xFC93A039, 0x655B59C3, 0x8F0CCC92, 0xFFEFF47D, 0x85845DD1,
    0x6FA87E4F, 0xFE2CE6E0, 0xA3014314, 0x4E0811A1, 0xF7537E82, 0xBD3AF235, 0x2AD7D2BB, 0xEB86D391,
};
static const uint8_t s_md5_turns[4][4] = { { 7, 12, 17, 22 }, { 5, 9, 14, 20 }, { 4, 11, 16, 23 }, { 6, 10, 15, 21 } };

static void md5_block(Md5 *m, const uint8_t *block)
{
    uint32_t x[16], a = m->a, b = m->b, c = m->c, d = m->d;
    int i;

    memcpy(x, block, sizeof x);
    for (i = 0; i < 64; i++) {
        uint32_t mixed, next, turn = s_md5_turns[i / 16][i % 4];
        int from;

        switch (i / 16) {
        case 0:  mixed = (b & c) | (~b & d); from = i; break;
        case 1:  mixed = (d & b) | (~d & c); from = (5 * i + 1) % 16; break;
        case 2:  mixed = b ^ c ^ d; from = (3 * i + 5) % 16; break;
        default: mixed = c ^ (b | ~d); from = 7 * i % 16; break;
        }
        mixed += a + s_md5_sines[i] + x[from];
        next = b + (mixed << turn | mixed >> (32 - turn));
        a = d;
        d = c;
        c = b;
        b = next;
    }
    m->a += a;
    m->b += b;
    m->c += c;
    m->d += d;
}

static void md5_start(Md5 *m)
{
    m->a = 0x67452301u;
    m->b = 0xEFCDAB89u;
    m->c = 0x98BADCFEu;
    m->d = 0x10325476u;
    m->size = 0;
}

static void md5_add(Md5 *m, const void *data, size_t size)
{
    const uint8_t *from = (const uint8_t *)data;
    size_t kept = (size_t)(m->size % 64);

    m->size += size;
    if (kept) {
        size_t part = 64 - kept < size ? 64 - kept : size;

        memcpy(m->block + kept, from, part);
        from += part;
        size -= part;
        if (kept + part < 64)
            return;
        md5_block(m, m->block);
    }
    for (; size >= 64; from += 64, size -= 64)
        md5_block(m, from);
    memcpy(m->block, from, size);
}

static void md5_end(Md5 *m, uint8_t digest[16])
{
    static const uint8_t padding[64] = { 0x80 };
    uint64_t bits = m->size * 8;

    md5_add(m, padding, (size_t)(m->size % 64 < 56 ? 56 - m->size % 64 : 120 - m->size % 64));
    md5_add(m, &bits, 8);
    memcpy(digest, &m->a, 4);
    memcpy(digest + 4, &m->b, 4);
    memcpy(digest + 8, &m->c, 4);
    memcpy(digest + 12, &m->d, 4);
}

static void md5_text(const uint8_t digest[16], char text[33])
{
    int i;

    for (i = 0; i < 16; i++)
        snprintf(text + 2 * i, 3, "%02x", digest[i]);
}

/* ── The files ─────────────────────────────────────────────── */

typedef struct {
    const char *setting;                /* the environment variable with its name */
    int looked, ended;
    FILE *file;
    Md5 sum;                            /* of all that was written to it */
} Recording;

static Recording s_pictures = { "ROBOTECH_RECORD_PICTURES" };
static Recording s_states = { "ROBOTECH_RECORD_STATE" };

/* A recording asked for that cannot be made ends the game: a run must not pass for recorded. */
static void give_up(const Recording *r, const char *why)
{
    fprintf(stderr, "[RECORD] %s: %s\n", r->setting, why);
    fflush(stderr);
    exit(2);
}

static void put(Recording *r, const void *data, size_t size)
{
    md5_add(&r->sum, data, size);
    if (fwrite(data, 1, size, r->file) != size)
        give_up(r, "the file cannot be written");
}

/* Whether the recording is asked for; its file is made the first time. */
static int recording(Recording *r)
{
    if (!r->looked) {
        const char *path = getenv(r->setting);

        r->looked = 1;
        if (path && *path) {
            r->file = fopen(path, "wb");
            if (!r->file)
                give_up(r, "the file cannot be made");
            md5_start(&r->sum);
        }
    }
    return r->file && !r->ended;
}

static void close_recording(Recording *r)
{
    r->ended = 1;
    if (fclose(r->file))
        give_up(r, "the file cannot be written");
}

/* ── The pictures ──────────────────────────────────────────── */

int record_PicturesOn(void)
{
    return recording(&s_pictures);
}

void record_Picture(unsigned picture, const uint8_t *bmp, size_t size)
{
    static const char title[] = "robotech pictures 1\n";
    static int started;
    char hash[33] = "none", line[64];
    uint8_t digest[16];
    Md5 sum;

    if (!recording(&s_pictures))
        return;
    if (!started) {
        started = 1;
        put(&s_pictures, title, sizeof title - 1);
    }
    if (bmp) {
        md5_start(&sum);
        md5_add(&sum, bmp, size);
        md5_end(&sum, digest);
        md5_text(digest, hash);
    }
    put(&s_pictures, line, (size_t)snprintf(line, sizeof line, "%05u %s\n", picture, hash));
}

static void end_pictures(unsigned pictures)
{
    char hash[33], line[80];
    uint8_t digest[16];

    md5_end(&s_pictures.sum, digest);
    md5_text(digest, hash);
    put(&s_pictures, line, (size_t)snprintf(line, sizeof line, "end %u %s\n", pictures, hash));
    close_recording(&s_pictures);
}

/* ── The layout ────────────────────────────────────────────── */

enum { S32, U32, FLAGS, F32, HANDLE, S16 };
enum { FIXED, POINTED };
enum { NONZERO, NOT_FREE, ANY_WORD };
#define DIRECT          0xFFFFFFFFu
/* When a field's words count: what is asked, of which offset, and against what number */
enum { WHEN_ALWAYS, WHEN_WITHIN, WHEN_WITHIN16, WHEN_OVER, WHEN_EQUAL };
#define WHEN(what, at, n)   ((uint32_t)(what) | (uint32_t)(n) << 4 | (uint32_t)(at) << 12)
#define WHEN_WHAT(when)     ((when) & 15u)
#define WHEN_NUMBER(when)   ((int32_t)((when) >> 4 & 0xFFu))
#define WHEN_AT(when)       ((when) >> 12)
#define ALWAYS              WHEN(WHEN_ALWAYS, 0, 0)
#define WITHIN(at)          WHEN(WHEN_WITHIN, at, 0)
#define WITHIN16(at)        WHEN(WHEN_WITHIN16, at, 0)
#define OVER(at, n)         WHEN(WHEN_OVER, at, n)
#define EQUAL(at, n)        WHEN(WHEN_EQUAL, at, n)

enum { ROW_VALUE, ROW_TABLE, ROW_OBJECTS, ROW_TYPES, ROW_FIELD };

static const struct {
    int row;
    const char *name;
    uint32_t v[6];                      /* what the row says after its name, in its order */
} s_rows[] = {
#define VALUE(name, address, kind, count, within)               { ROW_VALUE, #name, { address, kind, count, within } },
#define TABLE(name, how, address, stride, count, alive, at)     { ROW_TABLE, #name, { how, address, stride, count, alive, at } },
#define OBJECTS(name, family, size, state)                      { ROW_OBJECTS, #name, { family, size, state } },
#define TYPES(first, last)                                      { ROW_TYPES, "", { first, last } },
#define FIELD(name, through, offset, kind, count, when)         { ROW_FIELD, #name, { through, offset, kind, count, when } },
#include "state_layout.h"
#undef VALUE
#undef TABLE
#undef OBJECTS
#undef TYPES
#undef FIELD
};
#define ROWS (sizeof s_rows / sizeof s_rows[0])

/* The same rows as text, which every recording starts with */
static const char s_layout[] =
#define VALUE(...)      "VALUE(" #__VA_ARGS__ ")\n"
#define TABLE(...)      "TABLE(" #__VA_ARGS__ ")\n"
#define OBJECTS(...)    "OBJECTS(" #__VA_ARGS__ ")\n"
#define TYPES(...)      "TYPES(" #__VA_ARGS__ ")\n"
#define FIELD(...)      "FIELD(" #__VA_ARGS__ ")\n"
#include "state_layout.h"
#undef VALUE
#undef TABLE
#undef OBJECTS
#undef TYPES
#undef FIELD
    ;

#define MAX_SECTIONS    32
#define SECTION_VALUES  0
#define SECTION_CENSUS  1
#define CENSUS_WORDS    2
#define VALUES_START    0               /* the variables' rows come first */

typedef struct {
    const char *name;
    size_t row;                         /* its TABLE or OBJECTS row */
    size_t field, end;                  /* its FIELD rows, from 'field' to before 'end' */
    uint32_t types[4];                  /* OBJECTS: a bit for each of the family's types */
    uint32_t words;                     /* the words one record of it has */
} Section;

static Section s_sections[MAX_SECTIONS];
static uint32_t s_section_count;
static uint32_t s_walked;               /* a bit for each family whose objects are recorded */

static uint32_t kind_size(uint32_t kind)
{
    return kind == S16 ? 2u : 4u;
}

/* A row of the layout that would read past its record ends the game: it is a mistake in state_layout.h. */
static void check_field(size_t row, uint32_t size)
{
    const uint32_t *v = s_rows[row].v;          /* through, offset, kind, count, when */
    uint32_t what = WHEN_WHAT(v[4]);

    if ((v[0] == DIRECT ? v[1] + kind_size(v[2]) * v[3] : v[0] + 4u) > size
        || (what != WHEN_ALWAYS && WHEN_AT(v[4]) + (what == WHEN_WITHIN16 ? 2u : 4u) > size)) {
        fprintf(stderr, "[RECORD] state_layout.h: %s is past the end of its record\n", s_rows[row].name);
        exit(2);
    }
}

/* The sections of the layout, from its rows. */
static void load_layout(void)
{
    Section *section = NULL;
    uint32_t size = 0;
    size_t i;

    s_sections[SECTION_VALUES].name = "Game";
    s_sections[SECTION_CENSUS].name = "Census";
    s_sections[SECTION_CENSUS].words = CENSUS_WORDS;
    s_section_count = 2;
    for (i = 0; i < ROWS; i++) {
        const uint32_t *v = s_rows[i].v;

        switch (s_rows[i].row) {
        case ROW_VALUE:
            s_sections[SECTION_VALUES].words += v[2];
            break;
        case ROW_TABLE:
        case ROW_OBJECTS:
            if (s_section_count == MAX_SECTIONS) {
                fprintf(stderr, "[RECORD] state_layout.h: more sections than there is room for\n");
                exit(2);
            }
            section = &s_sections[s_section_count++];
            section->name = s_rows[i].name;
            section->row = i;
            section->field = section->end = i + 1;
            size = s_rows[i].row == ROW_TABLE ? v[2] : v[1];
            if (s_rows[i].row == ROW_OBJECTS)
                s_walked |= 1u << v[0];
            break;
        case ROW_TYPES: {
            uint32_t type;

            for (type = v[0]; type <= v[1]; type++)
                section->types[type / 32] |= 1u << type % 32;
            section->field = section->end = i + 1;
            break;
        }
        case ROW_FIELD:
            check_field(i, size);
            section->words += v[3];
            section->end = i + 1;
            break;
        }
    }
    s_walked &= ~1u;                    /* (family 0 is the entries, not a family) */
}

/* ── The game's memory ─────────────────────────────────────── */

#define GAME_MEMORY     0x04000000u     /* the console's 64 MB, all of it mapped */
#define GAME_MEMORY_LOW 0x00010000u     /* where the XBE starts */

/* Whether so many bytes from an address, words, are the game's memory. */
static int readable(uint32_t va, uint32_t size)
{
    return va >= GAME_MEMORY_LOW && va < GAME_MEMORY && size <= GAME_MEMORY - va && !(va & 3u);
}

/* Both are for addresses already seen to be readable. */
static uint32_t word_at(uint32_t va)
{
    uint32_t value;

    memcpy(&value, (const void *)((uintptr_t)va + g_xbox_mem_offset), 4);
    return value;
}

static int32_t half_at(uint32_t va)
{
    int16_t value;

    memcpy(&value, (const void *)((uintptr_t)va + g_xbox_mem_offset), 2);
    return value;
}

/* ── One picture's state ───────────────────────────────────── */

#define MAX_RECORDS     0x4000
#define MAX_WORDS       0x80000
#define MAX_ERRORS      8

typedef struct {
    uint32_t section, key;
    uint32_t at;                        /* its first word */
} Record;

typedef struct {
    uint32_t records, words;
    Record record[MAX_RECORDS];
    uint32_t word[MAX_WORDS];
} State;

static State *s_now, *s_before;
static char s_error[MAX_ERRORS][160];
static uint32_t s_errors;               /* the picture's, up to MAX_ERRORS of them kept */

/* Something of this picture's state that cannot be read. */
static void unreadable(const char *format, ...)
{
    va_list args;

    if (s_errors < MAX_ERRORS) {
        va_start(args, format);
        vsnprintf(s_error[s_errors], sizeof s_error[0], format, args);
        va_end(args);
    }
    s_errors++;
}

/* A record of a section, and the room for its words; NULL when there is none. */
static uint32_t *add_record(uint32_t section, uint32_t key)
{
    uint32_t words = s_sections[section].words;
    Record *record;

    if (s_now->records == MAX_RECORDS || words > MAX_WORDS - s_now->words) {
        unreadable("more state than there is room for (%s)", s_sections[section].name);
        return NULL;
    }
    record = &s_now->record[s_now->records++];
    record->section = section;
    record->key = key;
    record->at = s_now->words;
    s_now->words += words;
    return s_now->word + record->at;
}

/* How many of a field's words count in the record at 'base'. */
static uint32_t field_count(uint32_t base, uint32_t count, uint32_t when)
{
    uint32_t at = base + WHEN_AT(when);
    int32_t number;

    switch (WHEN_WHAT(when)) {
    case WHEN_WITHIN:
    case WHEN_WITHIN16:
        number = WHEN_WHAT(when) == WHEN_WITHIN ? (int32_t)word_at(at) : half_at(at);
        return number <= 0 ? 0 : (uint32_t)number < count ? (uint32_t)number : count;
    case WHEN_OVER:
        return (int32_t)word_at(at) > WHEN_NUMBER(when) ? count : 0;
    case WHEN_EQUAL:
        return (int32_t)word_at(at) == WHEN_NUMBER(when) ? count : 0;
    }
    return count;
}

/* The record of a section that is at 'base', whose bytes are readable. */
static void add_fields(uint32_t section, uint32_t key, uint32_t base)
{
    uint32_t *to = add_record(section, key);
    size_t i;

    if (!to)
        return;
    for (i = s_sections[section].field; i < s_sections[section].end; i++) {
        const uint32_t *v = s_rows[i].v;        /* through, offset, kind, count, when */
        uint32_t size = kind_size(v[2]), from = base, count = field_count(base, v[3], v[4]), k;

        if (v[0] != DIRECT) {
            from = word_at(base + v[0]);
            if (!from) {
                count = 0;
            } else if (!readable(from, v[1] + size * v[3])) {
                unreadable("%s %X: %s is at 0x%08X", s_sections[section].name, key, s_rows[i].name, from + v[1]);
                count = 0;
            }
        }
        from += v[1];
        for (k = 0; k < v[3]; k++, from += size)
            *to++ = k >= count ? 0 : v[2] == S16 ? (uint32_t)half_at(from) : word_at(from);
    }
}

static void add_values(void)
{
    uint32_t *to = add_record(SECTION_VALUES, 0);
    size_t i;

    if (!to)
        return;
    for (i = VALUES_START; i < ROWS && s_rows[i].row == ROW_VALUE; i++) {
        const uint32_t *v = s_rows[i].v;        /* address, kind, count, within */
        uint32_t count = v[2], k;

        if (v[3]) {
            int32_t within = (int32_t)word_at(v[3]);

            if (within < 0 || (uint32_t)within > count)
                unreadable("%s: %d in use of %u", s_rows[i].name, (int)within, (unsigned)count);
            else
                count = (uint32_t)within;
        }
        for (k = 0; k < v[2]; k++)
            *to++ = k < count ? word_at(v[0] + 4u * k) : 0;
    }
}

/* Whether a table's record at 'base' is in use. */
static int in_use(uint32_t base, uint32_t stride, uint32_t alive, uint32_t at)
{
    uint32_t i;

    if (alive == NONZERO)
        return word_at(base + at) != 0;
    if (alive == NOT_FREE && word_at(base + at) == 0xFFFFFFFFu)
        return 0;
    for (i = 0; i < stride; i += 4)
        if (word_at(base + i))
            return 1;
    return 0;
}

static void add_table(uint32_t section)
{
    const uint32_t *v = s_rows[s_sections[section].row].v;     /* how, address, stride, count, alive, at */
    uint32_t base = v[1], stride = v[2], count = v[3], i;

    if (v[0] == POINTED) {
        base = word_at(v[1]);
        count = word_at(v[3]);
        if (!base)
            return;
    }
    if (count > GAME_MEMORY / stride || !readable(base, count * stride)) {
        unreadable("%s: %u records at 0x%08X", s_sections[section].name, (unsigned)count, base);
        return;
    }
    for (i = 0; i < count; i++, base += stride)
        if (in_use(base, stride, v[4], v[5]))
            add_fields(section, i, base);
}

/* ── The game's objects ────────────────────────────────────── */

#define FAMILIES_VA         0x002B5D80u     /* GameObjectFamilies, by their number: 0 for none */
#define FAMILIES            32
#define FAMILY_SIZE         0x218u          /* GameObjectFamily */
#define FAMILY_TYPES        0x010u
#define FAMILY_TYPE_COUNT   0x20Cu
#define FAMILY_TYPES_MAX    127
#define TYPE_SIZE           0x44u           /* GameObjectType */
#define TYPE_OBJECT_SIZE    0x00u
#define TYPE_ENTRIES        0x24u
#define TYPE_MADE           0x28u
#define TYPE_CAPACITY       0x2Cu
#define TYPE_FIRST          0x32u
#define TYPE_COUNT          0x34u
#define TYPE_SERIAL         0x38u
#define ENTRY_SIZE          0x1Cu           /* GameObjectEntry, before its object */
#define ENTRY_STATE         0x0Cu
#define ENTRY_NEXT          0x14u
#define STATE_NONE          0x7FFF
#define POOL_MAX            2048            /* a handle's index has 11 bits */
#define OBJECT_SIZE_MAX     0x10000u
#define HANDLE_SERIAL       0x7F800000u     /* none of these once it is destroyed */
#define HANDLE_PLACE        0x007FFFFFu     /* the family (5 bits), the type (7) and the index */

/* A living object: its entry's record and those of its type. */
static void add_object(uint32_t family, uint32_t type, uint32_t size, uint32_t entry)
{
    uint32_t handle = word_at(entry), section;
    int32_t state = half_at(entry + ENTRY_STATE);

    for (section = SECTION_CENSUS + 1; section < s_section_count; section++) {
        const Section *s = &s_sections[section];
        const uint32_t *v = s_rows[s->row].v;       /* family, size, state */

        if (s_rows[s->row].row != ROW_OBJECTS)
            continue;
        if (!v[0]) {
            add_fields(section, handle, entry);
        } else if (v[0] == family && s->types[type / 32] >> type % 32 & 1u) {
            if (size < v[1])
                unreadable("%s: an object of family %u type %u has 0x%X bytes", s->name, family, type, size);
            else if (!v[2] || (state != STATE_NONE && state >= (int32_t)v[2]))
                add_fields(section, handle, entry + ENTRY_SIZE);
        }
    }
}

/* The living objects of a type, along its ring. An object destroyed whose entry has not been freed yet is
 * still in it, without its serial. */
static void add_ring(uint32_t family, uint32_t type, uint32_t va)
{
    static uint8_t seen[POOL_MAX];
    uint32_t size = word_at(va + TYPE_OBJECT_SIZE), stride = size + ENTRY_SIZE;
    uint32_t entries = word_at(va + TYPE_ENTRIES), made = word_at(va + TYPE_MADE);
    uint32_t count = word_at(va + TYPE_COUNT), k;
    int32_t first = half_at(va + TYPE_FIRST), i = first;

    if (!count && first == -1)
        return;
    if (!count || count > made || made > word_at(va + TYPE_CAPACITY) || made > POOL_MAX
        || size > OBJECT_SIZE_MAX || size % 4 || !readable(entries, made * stride)) {
        unreadable("family %u type %u: %d objects from entry %d, of %u made of 0x%X bytes at 0x%08X", family, type,
                   (int)count, (int)first, (unsigned)made, (unsigned)size, entries);
        return;
    }
    memset(seen, 0, made);
    for (k = 0; k < count; k++) {
        uint32_t entry, handle;

        if (i < 0 || (uint32_t)i >= made || seen[i]) {
            unreadable("family %u type %u: entry %d %s after %u of its ring's %u", family, type, (int)i,
                       i < 0 || (uint32_t)i >= made ? "is not in its pool" : "comes again", (unsigned)k,
                       (unsigned)count);
            return;
        }
        seen[i] = 1;
        entry = entries + (uint32_t)i * stride;
        handle = word_at(entry);
        if ((handle & HANDLE_PLACE) != (family << 18 | type << 11 | (uint32_t)i)) {
            unreadable("family %u type %u: entry %d has the handle 0x%08X", family, type, (int)i, handle);
            return;
        }
        if (handle & HANDLE_SERIAL)
            add_object(family, type, size, entry);
        i = half_at(entry + ENTRY_NEXT);
    }
    if (i != first)
        unreadable("family %u type %u: its ring of %u goes on to entry %d", family, type, (unsigned)count, (int)i);
}

/* Each type's Census, or the objects of the families the layout has. */
static void add_families(int census)
{
    uint32_t family, type;

    for (family = 0; family < FAMILIES; family++) {
        uint32_t va = word_at(FAMILIES_VA + 4u * family), types;

        if (!va || (!census && !(s_walked >> family & 1u)))
            continue;
        types = readable(va, FAMILY_SIZE) ? word_at(va + FAMILY_TYPE_COUNT) : FAMILY_TYPES_MAX + 1;
        if (types > FAMILY_TYPES_MAX) {
            if (census)
                unreadable("family %u is at 0x%08X, with too many types or outside the memory", family, va);
            continue;
        }
        for (type = 0; type < types; type++) {
            uint32_t of = word_at(va + FAMILY_TYPES + 4u * type), *to;

            if (!of)
                continue;
            if (!readable(of, TYPE_SIZE)) {
                if (census)
                    unreadable("family %u type %u is at 0x%08X", family, type, of);
            } else if (!census) {
                add_ring(family, type, of);
            } else if ((to = add_record(SECTION_CENSUS, family << 8 | type)) != NULL) {
                to[0] = word_at(of + TYPE_SERIAL);
                to[1] = word_at(of + TYPE_COUNT);
            }
        }
    }
}

/* ── Writing it down ───────────────────────────────────────── */

static uint8_t *s_bytes;                /* a picture's record as it is made */
static size_t s_byte_count, s_byte_room;

static void out_bytes(const void *data, size_t size)
{
    if (size > s_byte_room - s_byte_count) {
        size_t room = (s_byte_count + size) * 2;
        uint8_t *bytes = (uint8_t *)realloc(s_bytes, room);

        if (!bytes)
            give_up(&s_states, "no memory");
        s_bytes = bytes;
        s_byte_room = room;
    }
    memcpy(s_bytes + s_byte_count, data, size);
    s_byte_count += size;
}

static void out_word(uint32_t value)
{
    out_bytes(&value, 4);
}

static void out_varint(uint32_t value)
{
    uint8_t bytes[5];
    size_t size = 0;

    for (; value >= 0x80u; value >>= 7)
        bytes[size++] = (uint8_t)(value | 0x80u);
    bytes[size++] = (uint8_t)value;
    out_bytes(bytes, size);
}

static int same_records(void)
{
    uint32_t i;

    if (s_now->records != s_before->records)
        return 0;
    for (i = 0; i < s_now->records; i++)
        if (s_now->record[i].section != s_before->record[i].section || s_now->record[i].key != s_before->record[i].key)
            return 0;
    return 1;
}

/* The words of the picture before's record like this one, or NULL. '*from' is where it is likely to be. */
static const uint32_t *words_before(const Record *record, uint32_t *from)
{
    uint32_t i, at;

    for (i = 0; i < s_before->records; i++) {
        at = (*from + i) % s_before->records;
        if (s_before->record[at].section == record->section && s_before->record[at].key == record->key) {
            *from = at + 1;
            return s_before->word + s_before->record[at].at;
        }
    }
    return NULL;
}

static void out_changes(void)
{
    static uint32_t *places;            /* the words that changed */
    uint32_t i, k, count = 0, from = 0, next = 0;

    if (!places && !(places = (uint32_t *)malloc(MAX_WORDS * sizeof *places)))
        give_up(&s_states, "no memory");
    for (i = 0; i < s_now->records; i++) {
        const Record *record = &s_now->record[i];
        const uint32_t *before = words_before(record, &from);

        for (k = 0; k < s_sections[record->section].words; k++)
            if (s_now->word[record->at + k] != (before ? before[k] : 0))
                places[count++] = record->at + k;
    }
    out_varint(count);
    for (i = 0; i < count; i++) {
        out_varint(places[i] - next);
        next = places[i] + 1;
    }
    for (i = 0; i < count; i++)
        out_word(s_now->word[places[i]]);
}

static void out_picture(unsigned picture, uint32_t session, uint32_t game_time)
{
    uint32_t kept = s_errors < MAX_ERRORS ? s_errors : MAX_ERRORS, i;

    s_byte_count = 0;
    out_word(picture);
    out_word(session);
    out_word(game_time);
    out_varint(kept);
    for (i = 0; i < kept; i++) {
        out_varint((uint32_t)strlen(s_error[i]));
        out_bytes(s_error[i], strlen(s_error[i]));
    }
    if (same_records()) {
        out_varint(0);
    } else {
        out_varint(1);
        out_varint(s_now->records);
        for (i = 0; i < s_now->records; i++) {
            out_varint(s_now->record[i].section);
            out_word(s_now->record[i].key);
        }
    }
    out_changes();
}

#define GAME_TIME_VA    0x0023A48Cu     /* vcGameTime */

static void start_states(void)
{
    uint32_t size = (uint32_t)(sizeof s_layout - 1);

    load_layout();
    s_now = (State *)calloc(1, sizeof *s_now);
    s_before = (State *)calloc(1, sizeof *s_before);
    if (!s_now || !s_before)
        give_up(&s_states, "no memory");
    put(&s_states, "RBSTATE1", 8);
    put(&s_states, &size, 4);
    put(&s_states, s_layout, size);
}

void record_State(unsigned picture)
{
    static uint32_t session, last_time;
    uint32_t game_time, section, size;
    State *before;

    if (!recording(&s_states))
        return;
    if (!s_now)
        start_states();
    before = s_before;                  /* the state of the picture before the last one is written over */
    s_before = s_now;
    s_now = before;
    s_now->records = s_now->words = 0;
    s_errors = 0;
    game_time = word_at(GAME_TIME_VA);
    if (game_time < last_time)
        session++;
    last_time = game_time;
    add_values();
    add_families(1);
    for (section = SECTION_CENSUS + 1; section < s_section_count; section++)
        if (s_rows[s_sections[section].row].row == ROW_TABLE)
            add_table(section);
    add_families(0);
    out_picture(picture, session, game_time);
    size = (uint32_t)s_byte_count;
    put(&s_states, "P", 1);
    put(&s_states, &size, 4);
    put(&s_states, s_bytes, s_byte_count);
}

static void end_states(unsigned pictures)
{
    uint32_t count = pictures;
    uint8_t digest[16];

    put(&s_states, "E", 1);
    put(&s_states, &count, 4);
    md5_end(&s_states.sum, digest);
    put(&s_states, digest, sizeof digest);
    close_recording(&s_states);
}

void record_End(unsigned pictures)
{
    if (recording(&s_pictures))
        end_pictures(pictures);
    if (recording(&s_states))
        end_states(pictures);
}
