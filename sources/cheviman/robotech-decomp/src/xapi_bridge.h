/**
 *    Name:        xapi_bridge.h
 *    Description: the entries of the XDK's XAPI the game calls, answered on the port's system
 *                 interface: files, the overlapped reads' events, the last error, strings, dates,
 *                 the disk
 *    Version:     0.1.0
 *    Created:     29-11-2026
 *    Modified:    29-11-2026
 *    Author:      Sebastian Toyos
 *
 *    Each takes its arguments from the guest stack and returns as the XDK's function does
 *    (recomp_manual.c puts it in that function's place). xapi_bridge.c says what each keeps of the
 *    original's contract.
 */
#ifndef XAPI_BRIDGE_H
#define XAPI_BRIDGE_H

/* 1 when the handle on the guest stack (the entry's first argument) is one of the port's, a file's or
 * an event's; 0 for one of xboxrecomp's kernel layer, which the XDK's own code still answers. */
int  xapi_PortHandle(void);
/* 1 when the event CreateEventA is asked for (its arguments on the guest stack) has to be the kernel
 * layer's: the movie player's, which its thread waits on, or a named one. */
int  xapi_KernelEvent(void);

/* files */
void xapi_bridge_CreateFileA(void);
void xapi_bridge_ReadFile(void);
void xapi_bridge_WriteFile(void);
void xapi_bridge_SetFilePointer(void);
void xapi_bridge_GetFileSize(void);
void xapi_bridge_GetFileSizeEx(void);
void xapi_bridge_GetFileTime(void);
void xapi_bridge_CancelIo(void);
void xapi_bridge_GetOverlappedResult(void);
void xapi_bridge_CreateEventA(void);
void xapi_bridge_CloseHandle(void);
void xapi_bridge_TouchDirectoryTimestamp(void);

/* the last error */
void xapi_bridge_GetLastError(void);
void xapi_bridge_SetLastError(void);

/* strings */
void xapi_bridge_lstrcpyA(void);
void xapi_bridge_lstrcpynA(void);
void xapi_bridge_lstrcatA(void);
void xapi_bridge_wsprintfW(void);

/* dates */
void xapi_bridge_FileTimeToSystemTime(void);
void xapi_bridge_GetLocalTime(void);
void xapi_bridge_FileTimeToLocalFileTime(void);

/* the disk and the memory units */
void xapi_bridge_XSetFileCacheSize(void);
void xapi_bridge_XGetDiskClusterSizeA(void);
void xapi_bridge_GetDiskFreeSpaceExA(void);
void xapi_bridge_XMUNameFromDriveLetter(void);

#endif
