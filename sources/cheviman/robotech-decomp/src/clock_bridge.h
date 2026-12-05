/**
 *    Name:        clock_bridge.h
 *    Description: the clock tied to the frames that recomp_manual.c routes the game's counter to
 *                 (clock_bridge.c)
 *    Version:     0.3.0
 *    Created:     25-10-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 */
#ifndef CLOCK_BRIDGE_H
#define CLOCK_BRIDGE_H

#include <stdint.h>

int clock_Virtual(void);                  /* ROBOTECH_VIRTUAL_CLOCK=1 */
void clock_QueryPerformanceCounter(void); /* replace the game's while the clock is virtual */
void clock_GetSystemTimeAsFileTime(void);
void clock_GetTickCount(void);
void clock_Init(void);                    /* after the kernel bridge: the thunk of KeQuerySystemTime */
uint64_t clock_VirtualTime(unsigned rate); /* the game's time so far, in 1/rate s (virtual clock) */
uint64_t clock_FramesTime(unsigned rate);  /* the frames presented alone, in 1/rate s */
uint64_t clock_SystemTime(void);          /* the date now, 100 ns units since 1601: the frames' or the host's */
void clock_QueryPerformanceFrequency(void); /* the game's, answered: the console's counter rate */

#endif
