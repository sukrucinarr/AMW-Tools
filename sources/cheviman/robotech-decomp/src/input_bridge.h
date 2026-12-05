/**
 *    Name:        input_bridge.h
 *    Description: the entries of XAPI's USB side (pads, memory units) recomp_manual.c answers on the host
 *                 (input_bridge.c)
 *    Version:     0.2.0
 *    Created:     25-10-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 */
#ifndef INPUT_BRIDGE_H
#define INPUT_BRIDGE_H

/* Each replaces XAPI's entry of its name: stdcall, it pops its arguments. */
void input_XInitDevices(void);
void input_XGetDevices(void);
void input_XGetDeviceChanges(void);
void input_XInputOpen(void);
void input_XInputClose(void);
void input_XInputGetCapabilities(void);
void input_XInputGetState(void);
void input_XInputSetState(void);    /* the rumble */
void input_XMountMUA(void);
void input_XUnmountMU(void);

/* in place of the memory unit driver's static constructor, which the C runtime's start-up calls */
void input_StaticConstructor(void);

#endif
