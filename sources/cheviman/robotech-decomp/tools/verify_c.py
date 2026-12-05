"""
Name:        verify_c.py
Description: checks functions' C, written by hand or by the decompiler, against the game's own machine code, with
             xboxrecomp's conformance harness
Version:     0.11.0
Created:     25-10-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

    py -3 tools/verify_c.py                 # the functions written by hand (src/game/)
    py -3 tools/verify_c.py --decompiled    # the ones the decompiler writes (src/decompiled/)
    py -3 tools/verify_c.py --decompiled vcRandom Matrix4x4Identity    # only these
    py -3 tools/verify_c.py --decompiled --source COPY.c NAME...       # another C, such as one with faults put in

xboxrecomp's tools.conformance maps the XBE where it was linked in a 32-bit
process, calls one of its functions with a set of argument vectors, runs a
C function `lifted_<address>` over the same arguments, and compares what each
leaves. It fills `lifted_` with its own recompiled C; here each one calls the
entry of the function src/game/ writes by hand instead
(tools/hand_functions.py finds them), or of the decompiler's, so the oracle is
the shipped binary itself. How the XBE is mapped and called, and its argument
vectors, are the toolkit's (tools.conformance.xbe_run, which is not changed);
how each function is run and compared is here. The 32-bit MSVC is the one
tools/conformance.py finds.

What is compared, in each vector, all of it and not only up to the first
difference: the memory the arguments point into, all the memory the XBE is
mapped in (the game's variables) and **what the function hands back**: eax or
nothing for one written by hand, and for one of the decompiler's the registers
that its entry sets and the float that it leaves in st(0), read from the entry
itself. What the original happens to leave in another register is not its
result. The two run on different stacks, so two addresses in them are the
same when the place in the stack is.

The C is compiled as in the game: in the toolkit's harness eax is a macro of
g_eax, for its own recompiled code, and a local of the decompiled C's with that
name became one called g_eax, which hid the register. So what a call handed back
was lost in 1,039 functions, and the check could tell a difference that is not
there or let by one that is. Now the registers' names are no macros there.

A function written by hand is checked when it is cdecl, hands eax or nothing
back, and its original calls nothing that is not written by hand too (read
from its machine code). One of the decompiler's is checked when it takes no
register and reads no argument past the twelve it is handed. The vectors have
four values, and the ones past the fourth are the same four again. The
decompiler's have some vectors more, whose memory is all zero or all pointers
into itself, which get more functions past their first pointer.

**A vector is not compared** when the original faults with it (it is not one
that it can be called with), or when the C calls code that is not in the
harness (recompiled, or the kernel's): each of those functions stops the vector
there, by its name. So they are not taken for the C's faults. The functions
written by hand are in the harness with the decompiler's, which call them: what
is compared is then both. Neither is a pass: each function's
counts are in results_hand.tsv and results_decompiled.tsv (analysis/verify_c/).
The functions with no vector compared are counted, and told by name for the
ones written by hand. A vector alike says little when its values mean
nothing to the function: the others are checked by the scenarios
(tools/scenario.py).

A function handed values that mean nothing to it can write anywhere, the
harness's own memory included. So what the harness keeps (the XBE as it is
loaded, what the original left, the arguments' memory) cannot be reached while
one runs: a function that tries faults. And all the memory that the XBE is
mapped in is put back before each run, its header and what is between its
sections too, so neither side sees what the other wrote there. The arguments
point into 64 KB, put back and compared whole, and not the toolkit's 4: past
them were the harness's own variables, which a function read as its own data
(other ones on each side) or wrote, and nothing put them back. Now there is
a MB that cannot be used at each side of them.

A function can read a local that nothing set, such as one that a read from a file
that has nothing left should have filled. On the original's side that was
what the harness had left on the stack, so it could be anything. Now the 16 KB
of stack under the arguments are filled before the original runs, as all of the
C's stack is, and **the original is run twice, with another filling each time**.
When what it leaves is not the same, or only one of the two faults, the vector
depends on what was there: it is told as such, and the C is not run with it.
That is not a pass, and it is not a fault of the C's.

A vector can end the harness, or not come back: the original has 5 seconds,
and the C 30, as here it is not optimised and can take some ten times as long. If it was the
original's side, the original cannot be called with that vector. If it was the
C's, or the C faults, the C is run again alone, in a harness where the original
has not run. When it does the same there, it is the C's. When it does not, what
the original left may be why, and the vector is told as not known. The run goes
on from the next vector, and after three of these ends in a function, from the
next function.

Every run needs the memory where the XBE was linked. Windows may have put
something there first: the toolkit's harness took any memory in use as its
own, and wrote the XBE over it. Here, what it did not reserve itself is not its
own, and the run starts again. What is there can be the harness's own
executable, and then it is there in every run of that file. So after some runs
a copy of it is run instead, which goes somewhere else.

It exits with 1 when anything differs, the C faults, ends the harness or does
not come back, a vector is not known, or no vector is compared.
"""
import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys

import capstone

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLKIT = os.path.join(os.path.dirname(REPO), "xboxrecomp")
XBE = os.path.join(REPO, "analysis", "default.xbe")
WORK = os.path.join(REPO, "analysis", "verify_c")
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, TOOLKIT)
import conformance  # noqa: E402  (tools/conformance.py: the 32-bit MSVC)
import hand_functions  # noqa: E402

FUNCTIONS = os.path.join(REPO, "analysis", "disasm", "functions.json")
DECOMPILED = os.path.join(REPO, "analysis", "decompiled_signatures.json")
DECOMPILED_C = os.path.join("src", "decompiled", "decompiled.c")
GLUE = os.path.join(REPO, "src", "game", "decomp.c")     # the calls into the recompiled code

ARGUMENTS = 12                  # how many words each function is handed
SCRATCH = 0x10000               # the bytes of the memory that the arguments point into
MAPPED = 0x002C0000             # the code and its data (up to .data's end) have to be mapped; the sections
                                # above (DOLBY, BINKDATA, the title images) never are
TRIES = 200                     # how many times a run starts again for the XBE's memory, one after another
SAME_FILE = 5                   # and how many of them with one copy of the harness
FILLED = 0x4000                 # the bytes of stack under the arguments that are filled before the original runs
ENDS = 3                        # how many vectors of a function may end the harness before the rest are left
HUNG = 77                       # the harness's exit code when a vector does not come back
REGISTERS = ("eax", "ecx", "edx", "ebx", "esi", "edi")
KINDS = REGISTERS + ("st0", "scratch", "sections")     # what can differ; the harness has them in this order

# The decompiler's vectors besides the toolkit's: what the memory has (0 the toolkit's bytes, 1 zero, 2 every
# word a pointer into itself), and the four values. 0x5C000000 + n is n bytes into that memory.
MORE = (
    (1, (0x5C000000, 0x5C000400, 0x00000001, 0x00000002)),
    (1, (0x5C000100, 0x00000001, 0x00000002, 0x00000003)),
    (2, (0x5C000000, 0x5C000400, 0x5C000800, 0x00000001)),
    (2, (0x5C000040, 0x00000002, 0x5C000200, 0x3F000000)),
    (2, (0x00000001, 0x5C000000, 0x5C000400, 0x3F800000)),
    (1, (0x5C000000, 0x3F800000, 0x40000000, 0xBF000000)),
    (0, (0x5C000000, 0x5C000200, 0x5C000400, 0x5C000600)),
    (1, (0x5C000000, 0x5C000200, 0x5C000400, 0x5C000600)),
)


def map_uninitialised(source, sections):
    """The harness maps each section's bytes in the file, its raw size, and
    restores them before every run. The game's variables are mostly past
    that, in .data's uninitialised part (vcRandomCount, vcScreenWidth, the
    class table): a function that reads one faulted on the original with every
    vector and was compared with nothing. So each section is mapped to its
    virtual size, the part past its bytes zero, as the console's loader leaves
    it, and all of it is restored before every run, so neither side sees what
    the other wrote there."""
    table_end = "static unsigned char *g_pristine[64];\n"
    mapped_hi = "uintptr_t hi = (uintptr_t)g_secs[i].va + g_secs[i].raw_size;"
    pristine = ("g_pristine[i] = (unsigned char *)malloc(g_secs[i].raw_size);\n"
                "        if (g_pristine[i])\n"
                "            memcpy(g_pristine[i], (void *)lo, g_secs[i].raw_size);")
    restore = ("memcpy((void *)(uintptr_t)g_secs[i].va, g_pristine[i],\n"
               "                   g_secs[i].raw_size);")
    if any(part not in source for part in (table_end, mapped_hi, pristine, restore)):
        sys.exit("the toolkit's harness maps the XBE otherwise than verify_c expects")
    spans = ", ".join("0x%08Xu" % max(s.vsize, s.raw_size) for s in sections)
    source = source.replace(table_end, table_end + "static const unsigned g_spans[] = { %s };\n" % spans, 1)
    source = source.replace(mapped_hi, "uintptr_t hi = (uintptr_t)g_secs[i].va + g_spans[i];", 1)
    source = source.replace(pristine, (
        "memset((void *)(lo + g_secs[i].raw_size), 0, g_spans[i] - g_secs[i].raw_size);\n"
        "        g_pristine[i] = (unsigned char *)malloc(g_spans[i]);\n"
        "        if (g_pristine[i])\n"
        "            memcpy(g_pristine[i], (void *)lo, g_spans[i]);"), 1)
    return source.replace(restore, "memcpy((void *)(uintptr_t)g_secs[i].va, g_pristine[i],\n"
                                   "                   g_spans[i]);", 1)


def swap(source, old, new, what):
    if source.count(old) != 1:
        sys.exit("the toolkit's harness %s otherwise than verify_c expects" % what)
    return source.replace(old, new)


def only_its_own_memory(source):
    """The harness takes memory that is in use where the XBE goes for its own, of an earlier section that shares
    the 64 KB. It can also be something of Windows', which the XBE is then written over. So what it
    reserves is kept, and only that is its own."""
    source = swap(source, "static int commit(uintptr_t lo, uintptr_t hi) {",
                  "static unsigned char g_ours[0x10000];\n"
                  "static int commit(uintptr_t lo, uintptr_t hi) {", "reserves memory")
    source = swap(source, "                         PAGE_EXECUTE_READWRITE) == (LPVOID)a)\n            continue;\n",
                  "                         PAGE_EXECUTE_READWRITE) == (LPVOID)a) {\n"
                  "            g_ours[a >> 16] = 1;\n            continue;\n        }\n", "reserves memory")
    return swap(source, "&& mbi.State == MEM_COMMIT)", "&& mbi.State == MEM_COMMIT && g_ours[a >> 16])",
                "reserves memory")


def apart_scratch(source):
    """The arguments' memory is SCRATCH bytes, in pages of its own: it is taken once the XBE is mapped, so as
    not to be where it goes, in the middle of memory that cannot be used (take_scratch, in RUN)."""
    source = swap(source, "#define SCRATCH_SIZE 0x1000\n", "#define SCRATCH_SIZE 0x%X\n" % SCRATCH,
                  "has the arguments' memory")
    return swap(source, "static unsigned char g_scratch[SCRATCH_SIZE];\n", "static unsigned char *g_scratch;\n",
                "has the arguments' memory")


def every_result(source):
    """The original is handed ARGUMENTS words and not four, and every register that can be a result is kept
    as it leaves it, st(0) too. The x87 is then left as the harness's own code needs it."""
    pushes = "".join("        push dword ptr [esi%s]\n" % ("+%d" % at if at else "") for at in (12, 8, 4, 0))
    source = swap(source, pushes, "".join("        push dword ptr [esi+%d]\n" % (4 * n)
                                          for n in reversed(range(ARGUMENTS)))
                  + "        mov  g_nat_sp, esp\n"
                  + "        mov  edx, g_fill\n"
                  + "        mov  eax, esp\n"
                  + "        mov  ecx, %d\n" % FILLED
                  + "    fill_under:\n"
                  + "        sub  eax, 4\n"
                  + "        mov  dword ptr [eax], edx\n"
                  + "        sub  ecx, 4\n"
                  + "        jnz  fill_under\n", "calls the original")
    source = swap(source, "static uint32_t g_nat_eax, g_nat_edx;\n",
                  "static uint32_t g_nat_eax, g_nat_ecx, g_nat_edx, g_nat_ebx, g_nat_esi, g_nat_edi;\n"
                  "static uint32_t g_nat_sp, g_fill;\n"
                  "static double g_nat_st0;\n", "keeps what the original leaves")
    return swap(source, "        mov  g_nat_eax, eax\n        mov  g_nat_edx, edx\n",
                "".join("        mov  g_nat_%s, %s\n" % (r, r) for r in REGISTERS)
                + "        fstp qword ptr g_nat_st0\n        finit\n        fldcw word ptr g_cw\n",
                "keeps what the original leaves")


# How each function is run and compared, in place of the toolkit's run_one and main. Its globals are the
# toolkit's: the registers' names are macros here (eax is g_eax). What it says is read by read_run.
RUN = r'''
#include <malloc.h>

#define OUTSIDE 0xE0520001u             /* the code of the exception that stops a vector */
enum { IN_EAX, IN_ECX, IN_EDX, IN_EBX, IN_ESI, IN_EDI, IN_ST0, IN_SCRATCH, IN_SECTIONS, KINDS };
static const char *const g_kind[KINDS] = { "eax", "ecx", "edx", "ebx", "esi", "edi", "st0", "scratch", "sections" };

#define GRANULES (IMAGE_HI >> 16)
#define GRANULE 0x10000u

/* What the harness keeps, out of the functions' reach while one runs (vault). */
typedef struct {
    unsigned char loaded[GRANULES][GRANULE];        /* the XBE's memory as it is loaded */
    unsigned char after[GRANULES][GRANULE];         /* and as the original left it */
    unsigned char seeds[3][SCRATCH_SIZE];
    unsigned char scratch_after[SCRATCH_SIZE];
    unsigned char other[GRANULES][GRANULE];         /* and with its stack filled with something else */
    unsigned char scratch_other[SCRATCH_SIZE];
} Vault;
static Vault *g_vault;
static const char *g_outside;           /* the function the vector stopped at */
static volatile LONG g_step;            /* goes up with each vector, and with each side of it */
static volatile LONG g_limit = 10;      /* how long what runs may take, in half seconds */

static void vault(DWORD access) {
    DWORD before;
    if (!VirtualProtect(g_vault, sizeof *g_vault, access, &before)) ExitProcess(4);
}

/* What a function that is not in the harness does: the vector ends there, and it is told by its name. */
void verify_outside(const char *name) {
    g_outside = name;
    RaiseException(OUTSIDE, EXCEPTION_NONCONTINUABLE, 0, NULL);
}

/* A call through a pointer that the harness has no function for. */
void recomp_icall_fail_log(uint32_t va) { (void)va; verify_outside("a call through a pointer"); }
void recomp_icall_not_code_log(uint32_t va) { (void)va; verify_outside("a call through a pointer, to no code"); }

/* The arguments' memory, with APART bytes that cannot be used before it and after. */
#define APART 0x100000u
static int take_scratch(void) {
    unsigned char *all = (unsigned char *)VirtualAlloc(NULL, 2 * APART + SCRATCH_SIZE, MEM_RESERVE, PAGE_NOACCESS);
    if (!all) return 0;
    g_scratch = (unsigned char *)VirtualAlloc(all + APART, SCRATCH_SIZE, MEM_COMMIT, PAGE_READWRITE);
    return g_scratch != NULL;
}

/* Both sides start from the same memory. */
static void start_side(int seed) {
    uint32_t g;
    for (g = 0; g < GRANULES; g++)
        if (g_ours[g]) memcpy((void *)(uintptr_t)(g * GRANULE), g_vault->loaded[g], GRANULE);
    memcpy(g_scratch, g_vault->seeds[seed], SCRATCH_SIZE);
    memset(g_stack, 0xCD, sizeof g_stack);
}

/* The first address the C left otherwise, 0 if none. */
static uint32_t image_differs(void) {
    uint32_t g, k;
    for (g = 0; g < GRANULES; g++) {
        const unsigned char *now = (const unsigned char *)(uintptr_t)(g * GRANULE);
        if (!g_ours[g] || !memcmp(g_vault->after[g], now, GRANULE)) continue;
        for (k = 0; k < GRANULE; k++)
            if (g_vault->after[g][k] != now[k]) return g * GRANULE + k;
    }
    return 0;
}

/* The same bits, or both no number. */
static int same_float(double a, double b) { return !memcmp(&a, &b, sizeof a) || (a != a && b != b); }

/* Where the run is, told as it gets there: when the harness ends, the last one says on which side it was. */
static void at(char stage, int function, int vec) {
    printf("@%c %d %d\n", stage, function, vec);
    fflush(stdout);
    g_limit = stage == 'C' ? 60 : 10;
    InterlockedIncrement(&g_step);
}

static DWORD g_code;
static int caught(DWORD code) { g_code = code; return EXCEPTION_EXECUTE_HANDLER; }

/* After an exception: the stack's guard page put back when the stack ran out, and the x87 as it has to be. */
static void recover(void) {
    if (g_code == EXCEPTION_STACK_OVERFLOW) _resetstkoflw();
    __asm { finit }
    __asm { fldcw word ptr g_cw }
}

/* What the original leaves. */
typedef struct {
    uint32_t registers[6], args;        /* args: where its arguments were */
    double st0;
} Left;

/* Runs the original, with its stack filled, and keeps what it leaves; 0 when it faults. */
static int run_native(int n, const uint32_t *args, int seed, int vec, uint32_t fill, Left *left,
                      unsigned char image[GRANULES][GRANULE], unsigned char *scratch) {
    volatile int faulted = 0;
    int i;

    start_side(seed);
    g_fill = fill;
    at('N', n, vec);
    vault(PAGE_NOACCESS);
    __try { call_native((void *)(uintptr_t)g_funcs[n], args); }
    __except (caught(GetExceptionCode())) { faulted = 1; }
    vault(PAGE_READWRITE);
    if (faulted) {
        recover();
        return 0;
    }
    left->registers[0] = g_nat_eax; left->registers[1] = g_nat_ecx; left->registers[2] = g_nat_edx;
    left->registers[3] = g_nat_ebx; left->registers[4] = g_nat_esi; left->registers[5] = g_nat_edi;
    left->st0 = g_nat_st0;
    left->args = g_nat_sp;
    memcpy(scratch, g_scratch, SCRATCH_SIZE);
    for (i = 0; i < (int)GRANULES; i++)
        if (g_ours[i]) memcpy(image[i], (void *)(uintptr_t)(i * GRANULE), GRANULE);
    return 1;
}

/* Whether the original left something else with its stack filled otherwise. */
static int depends_on_stack(int n, const Left *a, const Left *b) {
    int i;
    for (i = 0; i < IN_ST0; i++)
        if ((g_gives[n] >> i & 1) && a->registers[i] != b->registers[i]) return 1;
    if ((g_gives[n] >> IN_ST0 & 1) && !same_float(a->st0, b->st0)) return 1;
    if (memcmp(g_vault->scratch_after, g_vault->scratch_other, SCRATCH_SIZE)) return 1;
    for (i = 0; i < (int)GRANULES; i++)
        if (g_ours[i] && memcmp(g_vault->after[i], g_vault->other[i], GRANULE)) return 1;
    return 0;
}

/* One vector; alone, with the C only. */
static void run_one(int n, const uint32_t *raw, int seed, int vec, int alone) {
    uint32_t args[ARGUMENTS], gives[6], where = 0, c_args, was = 0, is = 0;
    Left native = { 0 }, other = { 0 };
    double st0;
    unsigned char *sp = g_stack + sizeof(g_stack) - 8192;
    volatile int faulted = 0;
    int i, k, scratch = -1;
    unsigned mask = 0;
    recomp_func_t lifted = lookup_lifted(g_funcs[n]);

    for (i = 0; i < ARGUMENTS; i++) args[i] = real_arg(raw[i & 3]);
    if (!alone) {
        int called = run_native(n, args, seed, vec, 0xCDCDCDCDu, &native, g_vault->after, g_vault->scratch_after);
        int again = run_native(n, args, seed, vec, 0, &other, g_vault->other, g_vault->scratch_other);

        if (!called && !again) {        /* not callable with these arguments */
            printf("@R %d %d n\n", n, vec);
            return;
        }
        if (!called || !again || depends_on_stack(n, &native, &other)) {
            printf("@R %d %d d\n", n, vec);
            return;
        }
    }

    start_side(seed);
    g_fp_cmp = 0; g_fp_cc = 0x4000; g_fp_control_word = 0x027Fu; g_mxcsr = 0x1F80u;
    memset(g_fp_stack, 0, sizeof g_fp_stack);
    /* one value on the x87 stack, matching the native side's fld */
    g_fp_top = 7; g_fp_stack[7] = g_fp_arg;
    g_eax = g_ecx = g_edx = g_ebx = g_esi = g_edi = 0;
    g_seh_ebp = g_ebp = 0;
    for (i = ARGUMENTS - 1; i >= 0; i--) { sp -= 4; memcpy(sp, &args[i], 4); }
    c_args = (uint32_t)(uintptr_t)sp;
    { uint32_t ret = 0xDEADBEEFu; sp -= 4; memcpy(sp, &ret, 4); }
    g_esp = (uint32_t)(uintptr_t)sp;

    at('C', n, vec);
    vault(PAGE_NOACCESS);
    __try { lifted(); }
    __except (caught(GetExceptionCode())) { faulted = 1; }
    vault(PAGE_READWRITE);
    at('H', n, vec);
    if (faulted) {
        recover();
        if (g_code == OUTSIDE) printf("@R %d %d o %s\n", n, vec, g_outside);
        else printf("@R %d %d f %08X\n", n, vec, (unsigned)g_code);
        return;
    }
    if (alone) {
        printf("@R %d %d c 0\n", n, vec);
        return;
    }
    gives[0] = g_eax; gives[1] = g_ecx; gives[2] = g_edx;
    gives[3] = g_ebx; gives[4] = g_esi; gives[5] = g_edi;
    st0 = g_fp_stack[g_fp_top & 7];
    if (memcmp(g_vault->scratch_after, g_scratch, SCRATCH_SIZE))
        for (i = 0; scratch < 0; i++)
            if (g_vault->scratch_after[i] != g_scratch[i]) scratch = i;
    where = image_differs();
    for (k = 0; k < KINDS; k++) {
        int apart;
        if (k < IN_ST0)                 /* an address in the stack is the same when the place in it is */
            apart = (g_gives[n] >> k & 1) && native.registers[k] != gives[k]
                    && !(native.registers[k] - native.args == gives[k] - c_args
                         && native.registers[k] - native.args + 0x8000u < 0x10000u);
        else if (k == IN_ST0) apart = (g_gives[n] >> k & 1) && !same_float(native.st0, st0);
        else apart = k == IN_SCRATCH ? scratch >= 0 : where != 0;
        if (!apart) continue;
        mask |= 1u << k;
        printf("       vec %d  args %08X %08X %08X %08X\n         ", vec, raw[0], raw[1], raw[2], raw[3]);
        if (k < IN_ST0)
            printf("%s: the original %08X, the C %08X\n", g_kind[k], native.registers[k], gives[k]);
        else if (k == IN_ST0)
            printf("st0: the original %.17g, the C %.17g\n", native.st0, st0);
        else {
            if (k == IN_SCRATCH) {
                memcpy(&was, g_vault->scratch_after + (scratch & ~3), 4);
                memcpy(&is, g_scratch + (scratch & ~3), 4);
                printf("scratch+%X", scratch & ~3);
            } else {
                memcpy(&was, g_vault->after[where >> 16] + (where & 0xFFFC), 4);
                memcpy(&is, (void *)(uintptr_t)(where & ~3u), 4);
                printf("memory at %08X", where & ~3u);
            }
            printf(": the original %08X, the C %08X\n", was, is);
        }
    }
    printf("@R %d %d c %u\n", n, vec, mask);
}

/* Ends the process when a side of a vector does not come back. */
static DWORD WINAPI watch(LPVOID nothing) {
    LONG last = -1;
    int still = 0;
    (void)nothing;
    for (;;) {
        Sleep(500);
        still = g_step == last ? still + 1 : 0;
        last = g_step;
        if (still >= g_limit) TerminateProcess(GetCurrentProcess(), HUNG);
    }
}

static void run_vector(int n, int v, int alone) {
    int of_toolkit = (int)(sizeof g_args / sizeof g_args[0]);
    g_fp_arg = g_fp_args[v % (int)(sizeof g_fp_args / sizeof g_fp_args[0])];
    if (v < of_toolkit) run_one(n, g_args[v], 0, v, alone);
    else run_one(n, g_more[v - of_toolkit] + 1, (int)g_more[v - of_toolkit][0], v, alone);
}

/* xbe_harness XBE FUNCTION VECTOR [alone]: every function from the one numbered FUNCTION, that one from its
 * vector VECTOR; with alone, that vector only, and only the C. */
int main(int argc, char **argv) {
    int i, v, first = argc > 2 ? atoi(argv[2]) : 0, vector = argc > 3 ? atoi(argv[3]) : 0;
    uint32_t g;
    if (!map_image(argc > 1 ? argv[1] : XBE_PATH)) return 3;
    for (i = 0; i < (int)(sizeof g_secs / sizeof g_secs[0]); i++)
        if (g_secs[i].va < MAPPED && !g_pristine[i]) return 3;
    g_vault = (Vault *)VirtualAlloc(NULL, sizeof *g_vault, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
    if (!g_vault || !take_scratch()) return 4;
    for (g = 0; g < GRANULES; g++)
        if (g_ours[g]) memcpy(g_vault->loaded[g], (void *)(uintptr_t)(g * GRANULE), GRANULE);
    for (i = 0; i < SCRATCH_SIZE; i++)          /* as the toolkit's harness has it, and why is there */
        g_vault->seeds[0][i] = (i % 64) >= 62 ? 0 : (unsigned char)(i * 7 + 1);
    for (i = 0; i < SCRATCH_SIZE / 4; i++) {
        uint32_t to = (uint32_t)(uintptr_t)(g_scratch + ((i * 16) & 0x7F0));
        memcpy(g_vault->seeds[2] + 4 * i, &to, 4);
    }
    { unsigned short cw = 0x027F; __asm { fldcw cw } }
    CreateThread(NULL, 65536, watch, NULL, STACK_SIZE_PARAM_IS_A_RESERVATION, NULL);
    if (argc > 4)
        run_vector(first, vector, 1);
    else
        for (i = first; i < (int)(sizeof g_funcs / sizeof g_funcs[0]); i++)
            for (v = i == first ? vector : 0; v < VECTORS; v++)
                run_vector(i, v, 0);
    printf("@END\n");
    return 0;
}
'''


def own_run(source, gives, more):
    """The toolkit's harness with RUN in place of its run_one and main: what each function hands back (gives,
    a bit for each of REGISTERS and one for st0, in the order the functions have) and the vectors besides
    the toolkit's."""
    start = "static void run_one(uint32_t va, const uint32_t *raw, int vec, int *shown) {\n"
    fail = "void recomp_icall_fail_log(uint32_t va) { (void)va; }\n"
    if source.count(start) != 1:
        sys.exit("the toolkit's harness runs the functions otherwise than verify_c expects")
    source = swap(source, fail, "void recomp_icall_fail_log(uint32_t va);\n", "logs a call through a pointer")
    rows = "".join("    { %du, %s },\n" % (seed, ", ".join("0x%08Xu" % v for v in values)) for seed, values in more)
    return source[:source.index(start)] + (
        "#define ARGUMENTS %d\n#define MAPPED 0x%08Xu\n#define HUNG %d\n" % (ARGUMENTS, MAPPED, HUNG)
        + "#define VECTORS ((int)(sizeof g_args / sizeof g_args[0]) + %d)\n" % len(more)
        + "static const unsigned g_gives[] = { %s };\n" % ", ".join("0x%Xu" % g for g in gives)
        + "static const uint32_t g_more[][5] = {\n%s};\n" % (rows or "    { 0u, 0u, 0u, 0u, 0u },\n")) + RUN


def entries_of(path):
    """Each entry's lines, by its name, of the decompiler's C."""
    entries, name = {}, None
    with open(path, encoding="utf-8") as file:
        for line in file:
            if line.startswith("void ") and line.endswith("_entry(void)\n"):
                name = line[len("void "):-len("(void)\n")]
                entries[name] = []
            elif line.startswith("}"):
                name = None
            elif name:
                entries[name].append(line)
    return {name: "".join(lines) for name, lines in entries.items()}


def handed_back(entry):
    """What an entry of the decompiler's hands back, a bit for each of REGISTERS and one for st0: each register
    that it sets to anything but what it had kept of it. ebp is left out: the harness calls with it in use."""
    gives = 0
    for register, value in re.findall(r"\bg_(e[a-ds][xi]|edi) = ([^;]+);", entry):
        if value != register + "_kept":
            gives |= 1 << REGISTERS.index(register)
    return gives | (1 << KINDS.index("st0") if "x87_push(" in entry else 0)


def build(conf, vcvars, includes, others):
    """The harness, with the C in others (each file by itself, as their own names may be the same) and
    with a function that stops the vector for each one that it calls and does not have. A
    first link tells which they are: so nothing is left for the second to find missing, which would be
    called at no address. Returns their names."""
    def run(what, *args):
        done = conf._cl(vcvars, WORK, " ".join(args))
        if done.returncode != 0:
            sys.exit("%s failed:\n%s" % (what, done.stdout + done.stderr))
        return done.stdout + done.stderr

    run("the harness's build", "/c /W3 /EHa", includes, "xbe_harness.c")
    objects = ["xbe_harness.obj"]
    for number, path in enumerate(others):
        objects.append("other_%d.obj" % number)
        run("the build of " + path, "/c /W3 /EHa", includes, '"%s"' % path, "/Fo" + objects[-1])
    objects = " ".join(objects)
    said = run("the harness's first link", objects, "/Fexbe_harness_first.exe /link /FORCE:UNRESOLVED")
    os.remove(os.path.join(WORK, "xbe_harness_first.exe"))
    missing = sorted({m.group(1) for m in re.finditer(r"LNK20(?:01|19)\b[^\n]*?\b_(\w+)", said)})
    with open(os.path.join(WORK, "xbe_outside.c"), "w", encoding="utf-8") as file:
        file.write("void verify_outside(const char *name);\n")
        file.writelines('void %s(void) { verify_outside("%s"); }\n' % (name, name) for name in missing)
    run("the harness's link", "/W3 xbe_outside.c", objects, "/Fexbe_harness.exe")
    return missing


class Harness:
    """Runs of the harness. One that could not have the XBE's memory is run again, after some times as a
    copy, which goes somewhere else."""

    def __init__(self):
        self.made = [os.path.join(WORK, "xbe_harness.exe")]
        self.again = 0

    def run(self, *args):
        for tried in range(TRIES):
            if tried and tried % SAME_FILE == 0:
                self.made.append(os.path.join(WORK, "xbe_harness_%d.exe" % len(self.made)))
                shutil.copyfile(self.made[0], self.made[-1])
            done = subprocess.run([self.made[-1], os.path.abspath(XBE), *(str(a) for a in args)],
                                  capture_output=True, timeout=7200)
            out = done.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
            if done.returncode != 3:
                return done.returncode, out
            self.again += 1
        sys.exit("the harness could not map the XBE's code in %d runs:\n%s" % (TRIES, out))

    def clean(self):
        for path in self.made[1:]:
            os.remove(path)


class Result:
    """What the vectors of one function gave."""

    def __init__(self):
        self.vectors = {}           # each one's letter: c compared, n the original cannot be called with it, o stops
                                    # outside, f the C faults, e the C ends the harness, h hangs, u not known, l left,
                                    # d it depends on what was on the original's stack
        self.kinds = dict.fromkeys(KINDS, 0)
        self.differ = self.ends = 0
        self.outside, self.lines, self.why = "", {}, []

    def count(self, letter):
        return sum(1 for one in self.vectors.values() if one == letter)


def read_run(out, results):
    """Puts what a run said in results. Returns the stage of a vector that did not end: its letter (N the
    original was running, C the C, H the harness), the function's number and the vector's, or None."""
    stage, lines = None, []
    for line in out.split("\n"):
        mark = re.match(r"@([NCHR]) (\d+) (\d+)(?: (\w)(?: (.*))?)?$", line)
        if not mark:
            if line.startswith(" "):
                lines.append(line)
            continue
        number, vector = int(mark.group(2)), int(mark.group(3))
        if mark.group(1) != "R":
            stage = (mark.group(1), number, vector)
            lines = []
            continue
        stage, result = None, results[number]
        result.vectors[vector] = mark.group(4)
        if mark.group(4) == "o":
            result.outside = result.outside or mark.group(5)
        elif mark.group(4) == "f":
            result.why.append((vector, "the C faults: exception " + mark.group(5)))
        elif mark.group(4) == "c" and int(mark.group(5)):
            result.differ += 1
            told = 0
            for k, kind in enumerate(KINDS):
                if int(mark.group(5)) >> k & 1:
                    if not result.kinds[kind]:          # the first of each kind is told, and all are counted
                        result.lines[kind] = lines[told:told + 2]
                    result.kinds[kind] += 1
                    told += 2
        lines = []
    return stage


def run_all(harness, count, vectors):
    """Runs every vector of every function, from the next one when one ends the harness. Returns their
    results."""
    results = [Result() for _ in range(count)]
    number = vector = 0
    while number < count:
        code, out = harness.run(number, vector)
        stage = read_run(out, results)
        if code == 0 and out.endswith("@END\n"):
            break
        if not stage:
            sys.exit("the harness ended with %08X and no vector was running:\n%s" % (code & 0xFFFFFFFF, out[-2000:]))
        letter, number, vector = stage
        result = results[number]
        result.vectors[vector] = {"N": "n", "C": "h" if code == HUNG else "e", "H": "u"}[letter]
        result.ends += 1
        if letter != "N":
            result.why.append((vector, "%s %s" % (
                "the C" if letter == "C" else "once the C had run, the harness",
                "does not come back" if code == HUNG else "ends with %08X" % (code & 0xFFFFFFFF))))
        vector += 1
        if result.ends == ENDS:
            result.vectors.update((v, "l") for v in range(vector, vectors))
            vector = vectors
        if vector == vectors:
            number, vector = number + 1, 0

    # the C alone, with each vector where it faulted, ended the harness or did not come back
    for number, result in enumerate(results):
        for vector, letter in sorted(result.vectors.items()):
            if letter not in "feh":
                continue
            code, out = harness.run(number, vector, "alone")
            alone = re.search(r"^@R \d+ \d+ (\w)", out, re.M)
            if letter == "f":
                same = code == 0 and alone is not None and alone.group(1) == "f"
            else:
                same = code == HUNG if letter == "h" else code not in (0, HUNG)
            result.why.append((vector, "alone, the C does it too" if same else
                               "alone, the C does not: what the original left may be why"))
            if not same:
                result.vectors[vector] = "u"
    return results


def calls_only(funcs):
    """The functions whose original reaches nothing but functions written by
    hand, through its calls and theirs: a direct call elsewhere, or any
    indirect one, on the way leaves one out."""
    data = open(XBE, "rb").read()
    base = struct.unpack_from("<I", data, 0x104)[0]
    count = struct.unpack_from("<I", data, 0x11C)[0]
    headers = struct.unpack_from("<I", data, 0x120)[0] - base
    sections = [struct.unpack_from("<5I", data, headers + i * 56)[1:] for i in range(count)]
    ends = {int(f["start"], 16): int(f["end"], 16) for f in json.load(open(FUNCTIONS))}
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    calls = {}
    for va in funcs:
        code = b""
        for start, size, raw, raw_size in sections:
            if start <= va < start + raw_size:
                code = data[raw + va - start: raw + ends.get(va, va) - start]
        targets = [ins.op_str for ins in md.disasm(code, va) if ins.mnemonic == "call"]
        calls[va] = None if any(not t.startswith("0x") or int(t, 16) not in funcs for t in targets)             else {int(t, 16) for t in targets}
    out = {va for va, c in calls.items() if c is not None}
    while True:                         # until no function reaches one left out
        dropped = {va for va in out if not calls[va] <= out}
        if not dropped:
            return out
        out -= dropped


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", help="only these functions")
    parser.add_argument("--decompiled", action="store_true", help="the functions the decompiler writes")
    parser.add_argument("--source", metavar="FILE", help="with --decompiled, another C in place of %s"
                                                         % DECOMPILED_C.replace("\\", "/"))
    args = parser.parse_args()
    if args.source and not args.decompiled:
        parser.error("--source needs --decompiled")
    from tools.conformance import xbe_run
    import tools.conformance.__main__ as conf

    vcvars = conformance.find_vcvars32()
    if not vcvars:
        sys.exit("no 32-bit MSVC (vcvars32.bat) found")

    # each function checked, by its address: its entry, the file that has it, and what it hands back
    left = {}
    if args.decompiled:
        source = os.path.abspath(args.source or os.path.join(REPO, DECOMPILED_C))
        entries = entries_of(source)
        with open(DECOMPILED, encoding="utf-8") as file:
            signatures = {int(va, 16): d for va, d in json.load(file).items()}
        funcs, what = {}, "written by the decompiler"
        for va, d in signatures.items():
            if d["entry"] not in entries:
                sys.exit("%s is not in %s" % (d["entry"], source))
            last = max([int(n) for n in re.findall(r"\bARG32\((\d+)\)", entries[d["entry"]])] or [-1])
            why = ("takes a register" if d["registers"] else
                   "reads past the %d arguments it is handed" % ARGUMENTS if last >= ARGUMENTS else None)
            if why:
                left[why] = left.get(why, 0) + 1
            else:
                funcs[va] = (d["entry"], source, handed_back(entries[d["entry"]]))
        total, checked = len(signatures), funcs
    else:
        found, _ = hand_functions.hand_functions()
        what, total = "written by hand", len(found)
        leaves = calls_only(found)
        eax = 1 << REGISTERS.index("eax")
        checked = {va: (f[0], os.path.join(REPO, f[1]), eax if f[4] == "int" else 0) for va, f in found.items()
                   if f[2] == "CDECL" and f[4] in ("int", "void") and va in leaves}
        left["is not cdecl, hands back something else, or calls one that is not written by hand"] = (
            total - len(checked))
        funcs = {va: (f[0], os.path.join(REPO, f[1])) for va, f in found.items()}
    if not total:
        sys.exit("no functions %s" % what)
    print("%d functions %s, %d checked here" % (total, what, len(checked)))
    for why, n in sorted(left.items()):
        print("  not checked: %d, each of which %s" % (n, why))
    if args.names:
        unknown = [n for n in args.names if n not in {f[0][:-len("_entry")] for f in checked.values()}]
        if unknown:
            sys.exit("not among the functions checked: %s" % ", ".join(unknown))
        checked = {va: f for va, f in checked.items() if f[0][:-len("_entry")] in args.names}
        print("only %d of them, as asked" % len(checked))

    # Each lifted_ calls an entry; the files that define them, and the calls
    # into the recompiled code, come in ahead of the first.
    data, sections, base = xbe_run.load(XBE)
    order = sorted(checked)
    names = [checked[va][0][:-len("_entry")] for va in order]
    lifted = [(va, checked[va][0], "void lifted_%08X(void) { %s(); }" % (va, checked[va][0])) for va in order]
    files = sorted({f[1] for f in funcs.values()})
    lifted[0] = (lifted[0][0], lifted[0][1],
                 "".join("#undef %s\n" % name for name in REGISTERS + ("esp",))     # no macros in the C
                 + "".join('#include "%s"\n' % path.replace("\\", "/") for path in files + [GLUE])
                 + lifted[0][2])
    os.makedirs(WORK, exist_ok=True)
    for old in ("xbe_harness.exe", "xbe_harness.obj", "xbe_outside.obj"):
        if os.path.exists(os.path.join(WORK, old)):
            os.remove(os.path.join(WORK, old))      # never run a harness of an earlier build
    harness = xbe_run.harness_source(os.path.abspath(XBE), sections, lifted, [(va, n, None) for va, n, _ in lifted])
    with open(os.path.join(WORK, "xbe_harness.c"), "w", encoding="utf-8") as file:
        file.write(own_run(every_result(apart_scratch(only_its_own_memory(
            map_uninitialised(harness, sections)))),
                           [checked[va][2] for va in order], MORE if args.decompiled else ()))
    by_hand = []
    if args.decompiled:
        by_hand = sorted({os.path.join(REPO, f[1]) for f in hand_functions.hand_functions()[0].values()}
                         - {GLUE})          # the harness has that one
    missing = build(conf, vcvars, " ".join('/I"%s"' % folder for folder in (
        os.path.join(TOOLKIT, "templates", "runtime"), os.path.join(REPO, "src", "game"),
        os.path.join(REPO, "src", "recomp", "gen"),         # symbols.h
        os.path.join(REPO, "src", "decompiled"))), by_hand)     # decompiled.h, x86.h
    print("%d functions that they call are not in the harness (analysis/verify_c/xbe_outside.c)" % len(missing))

    harness = Harness()
    each = len(xbe_run.ARG_VECTORS) + (len(MORE) if args.decompiled else 0)
    results = run_all(harness, len(order), each)
    harness.clean()
    if harness.again:
        print("the XBE's memory was taken in %d runs, which started again (%d copies of the harness)"
              % (harness.again, len(harness.made) - 1))
    if any(set(result.vectors) != set(range(each)) for result in results):
        sys.exit("the harness did not tell of every vector of every function")

    # each function in one group, the first of these that it is in
    groups = {name: [] for name in ("ends", "differs", "faults", "not known", "same", "outside", "depends", "not called")}
    rows = ["address\tfunction\tgroup\tcompared\tthe original cannot be called\tdepends on its stack\t"
            "stops outside\tthe C faults\t"
            "the C ends or hangs\tnot known\tleft\tdiffer\t%s\tfirst outside" % "\t".join(KINDS)]
    vectors = mismatches = skipped = 0
    for n, (va, result) in enumerate(zip(order, results)):
        compared, stopped, faults = result.count("c"), result.count("o"), result.count("f")
        ends, unknown = result.count("e") + result.count("h"), result.count("u")
        vectors += compared + faults + ends
        mismatches += result.differ + faults + ends
        skipped += result.count("l")
        group = ("ends" if ends else "differs" if result.differ else "faults" if faults else
                 "not known" if unknown else "same" if compared else "outside" if stopped else
                 "depends" if result.count("d") else "not called")
        groups[group].append(n)
        rows.append("\t".join(["%08X" % va, names[n], group] + [str(x) for x in (
            compared, result.count("n"), result.count("d"), stopped, faults, ends, unknown, result.count("l"), result.differ,
            *(result.kinds[kind] for kind in KINDS))] + [result.outside]))
        if group in ("ends", "differs", "faults", "not known"):
            found = ["%s in %d" % (kind, x) for kind, x in result.kinds.items() if x]
            found += ["%s in %d" % (text, x) for text, x in (
                ("the C faults", faults), ("the C ends the harness or hangs", ends), ("not known", unknown)) if x]
            print("%s %s (0x%08X): %s; %d vectors compared, %d stop outside, %d left"
                  % ("UNKNOWN" if group == "not known" else "FAIL", names[n], va, ", ".join(found), compared,
                     stopped, result.count("l")))
            for lines in result.lines.values():
                print("\n".join(lines))
            for vector, why in sorted(result.why, key=lambda one: one[0]):
                print("       vec %d: %s" % (vector, why))
    table = os.path.join(WORK, "results_%s.tsv" % ("decompiled" if args.decompiled else "hand"))
    with open(table, "w", encoding="utf-8", newline="\n") as file:
        file.write("\n".join(rows) + "\n")

    print("%d function vectors from the title, %d mismatches" % (vectors, mismatches))
    print("functions: %d the same in every vector compared (%d of them with others that stop outside), %d differ, "
          "the C of %d more faults, the C of %d ends the harness or hangs, and %d more have vectors not known; with "
          "no vector compared, %d (the C stops outside in some), %d (what the original does depends on what was on "
          "its stack in some) and %d (the original cannot be called with any)"
          % (len(groups["same"]), sum(1 for n in groups["same"] if results[n].count("o")), len(groups["differs"]),
             len(groups["faults"]), len(groups["ends"]), len(groups["not known"]), len(groups["outside"]),
             len(groups["depends"]), len(groups["not called"])))
    print("%d vectors, of %d functions, depend on what was on the original's stack"
          % (sum(result.count("d") for result in results), sum(1 for result in results if result.count("d"))))
    print("%d vectors were left, after %d ends in their function; every function's counts are in %s"
          % (skipped, ENDS, os.path.relpath(table, REPO)))
    if not args.decompiled and groups["not called"]:
        print("compared with nothing, every vector faulted on the original: %s"
              % ", ".join(names[n] for n in groups["not called"]))
    if not vectors:
        print("no vector was compared")         # nothing compared is not a pass
    sys.exit(0 if vectors and not mismatches and not groups["not known"] else 1)


if __name__ == "__main__":
    main()
