/**
 *    Name:        crt_math.c
 *    Description: the entries of the C runtime's math tables that the recompiler has no function at
 *    Version:     0.1.0
 *    Created:     01-12-2026
 *    Modified:    01-12-2026
 *    Author:      Sebastian Toyos
 *
 *    The C runtime's two-argument functions classify their arguments (a number, 0, infinite or not a
 *    number), take one of 16 addresses from a table of their own by the two classes, and jump there. Two
 *    addresses of fmod's table (0x001BB448) are in the middle of code where the disassembler found no
 *    function to start, and nothing else goes to them: 0x0014ABC8 (1 of the 16) and 0x0014AC6A (7). A jump
 *    to one was told and skipped, so both arguments stayed on the x87's stack, with one of them as
 *    the result. The other tables of these dispatchers have none missing (1-12-2026).
 *
 *    Each takes both arguments off the stack and leaves its result there, as the machine code does, and
 *    the return address off the guest's. They work in the dispatcher's frame, in EBP.
 */
#include <stddef.h>

#include "recomp_types.h"

#include "crt_math.h"

#define INDEFINITE      0x001BB6FCu     /* the x87's indefinite value, 80 bits */
#define ERROR_KIND(ebp) MEM8((ebp) - 0x90u)     /* in the dispatcher's frame: 0 none, 1 a domain error */

/* The two arguments off the x87's stack, and the result on it. */
static void result_of_two(double result)
{
    g_fp_top = (g_fp_top + 1) & 7;
    g_fp_stack[g_fp_top] = result;
}

/* 0x0014ABC8: the result is 0. */
static void leave_zero(void)
{
    result_of_two(0.0);
    g_esp += 4u;
}

/* 0x0014AC6A: the result is the indefinite value, and a domain error when none was told yet. */
static void leave_indefinite(void)
{
    uint32_t ebp = g_seh_ebp;

    result_of_two(recomp_f80_load(((uint64_t)MEM32(INDEFINITE + 4u) << 32) | MEM32(INDEFINITE),
                                  MEM16(INDEFINITE + 8u)));
    if ((int8_t)ERROR_KIND(ebp) <= 0)
        ERROR_KIND(ebp) = 1u;
    g_ebp = g_seh_ebp = ebp;
    g_esp += 4u;
}

void (*crt_math_At(uint32_t address))(void)
{
    switch (address) {
    case 0x0014ABC8u: return leave_zero;
    case 0x0014AC6Au: return leave_indefinite;
    default:          return NULL;
    }
}
