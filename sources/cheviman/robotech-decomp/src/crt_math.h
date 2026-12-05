/**
 *    Name:        crt_math.h
 *    Description: the entries of the C runtime's math tables that the recompiler has no function at
 *                 (crt_math.c)
 *    Version:     0.1.0
 *    Created:     01-12-2026
 *    Modified:    01-12-2026
 *    Author:      Sebastian Toyos
 */
#ifndef CRT_MATH_H
#define CRT_MATH_H

#include <stdint.h>

/* The function at one of those addresses, NULL for any other. */
void (*crt_math_At(uint32_t address))(void);

#endif
