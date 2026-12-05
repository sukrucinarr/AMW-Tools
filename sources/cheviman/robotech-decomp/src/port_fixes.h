/**
 *    Name:        port_fixes.h
 *    Description: the port's fixes of the game's own bugs, each behind a setting that is on by default
 *                 (port_fixes.c)
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 */
#ifndef PORT_FIXES_H
#define PORT_FIXES_H

/* The fixes, by the name of their setting: ROBOTECH_FIX_<NAME>=0 turns one off, ROBOTECH_FIXES=0 all of
 * them (a fix's own setting wins); the game then runs as the original does, bug for bug, which is how the
 * scenarios compared with the original run (tools/scenario.py). */
enum port_fix {
    PORT_FIX_LOADING_PROGRESS,  /* the loading screen's disks stop at 90 per cent of the load */
    PORT_FIX_SAVE_NAME,         /* a save whose record or profile name is too long is a damaged save */
    PORT_FIX_COUNT
};

int port_FixOn(enum port_fix fix);

/* StorageDeviceReadSaveGame (0x0012E4B0) with its record checked, for recomp_manual.c's wrapper: 'read'
 * is the game's own function. */
void port_StorageDeviceReadSaveGame(void (*read)(void));

#endif
