/**
 *    Name:        xboxrecomp.h
 *    Description: what src/input_bridge.c needs of xboxrecomp's header, to build it without the game
 *    Version:     0.1.0
 *    Created:     01-12-2026
 *    Modified:    01-12-2026
 *    Author:      Sebastian Toyos
 *
 *    Found in place of <xbox/xboxrecomp.h> by scripts_port.c only (check_scripts.py), never by the game. It
 *    has no type of its own: the pads' and the memory's are xboxrecomp's.
 */
#ifndef CHECK_SCRIPTS_XBOXRECOMP_H
#define CHECK_SCRIPTS_XBOXRECOMP_H

#include "xbox_memory_layout.h"
#include "xinput_xbox.h"

#endif
